"""请求中间件 —— 公共文件服务、请求钩子注册。

设计原则：所有请求钩子在此模块集中管理，避免在 app.py 中散落。
"""

import threading
import time
from urllib.parse import urlparse

from flask import g, redirect, request, session
from werkzeug.exceptions import HTTPException

from core.shared.ip import get_client_ip

# 跳过公共文件服务的路径前缀（这些路径由 Flask 蓝图处理）
# 注意：不要在这里放 '/'——startswith('/') 对所有路径都为真，
# 会导致公共路径映射（尤其是目录内文件）永远无法命中而返回 404。
# 根路径 '/' 由 _should_skip_public_serve() 单独判断。
ROUTE_PREFIXES = (
    '/static/', '/admin', '/api/',
    '/docs',
    '/login', '/register', '/settings',
    '/music', '/sitemap.xml',
)


def _should_skip_public_serve(path):
    """判断请求路径是否跳过公共文件服务（交给 Flask 路由处理）。

    根路径 '/' 必须跳过（否则可能覆盖首页）；其余按前缀判断。
    """
    return path == '/' or path.startswith(ROUTE_PREFIXES)


# ---------------------------------------------------------------------------
# 安全响应标头（Security Headers）
# ---------------------------------------------------------------------------
# 全站安全标头统一在此集中配置，并通过 after_request 钩子下发，方便调试与维护。
# 所有标头对 HTML 页面、JSON API、SSE 流与静态资源统一生效。
#
# —— 为「不误伤站点自身功能」所做的取舍（勿随意收紧，否则会锁死自己）——
#   1) CSP script-src 保留 'unsafe-inline'：全站 14+ 个模板使用内联事件属性
#      （onclick/onsubmit/onchange 等）与内联初始化 <script>（登录/注册/上传/
#      文档/首页等），在迁移为外置脚本 + 哈希前不可移除；
#   2) CSP img-src 放行 https:：允许引用外部图片资源；
#   3) CSP 不启用 upgrade-insecure-requests / COEP：避免 HTTP 部署模式
#      下静态资源与 HLS(blob worker) 被强制升级/限制而无法加载；
#   4) HSTS 仅对 HTTPS 请求下发：HTTP 部署下若强制 HSTS，浏览器会拒绝访问。
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "font-src 'self' data:; "
    "connect-src 'self' blob:; "
    "media-src 'self' blob:; "
    "worker-src 'self' blob:; "
    "child-src 'self' blob:; "
    "frame-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)

# 浏览器功能权限：默认拒绝敏感能力，仅放行本域剪贴板写入与麦克风。
# 麦克风仍由浏览器逐次询问用户授权；全站放行是为了无刷新切页进入直播页时
# 不需要整页刷新也能取得麦克风权限。
PERMISSIONS_POLICY = (
    "geolocation=(), camera=(), microphone=(self), payment=(), usb=(), "
    "magnetometer=(), gyroscope=(), accelerometer=(), clipboard-write=(self)"
)

# 音频直播页面同样使用放行麦克风的策略（保留独立常量，便于后续按需收紧）。
LIVE_MIC_PERMISSIONS_POLICY = (
    "geolocation=(), camera=(), microphone=(self), payment=(), usb=(), "
    "magnetometer=(), gyroscope=(), accelerometer=(), clipboard-write=(self)"
)
# 旧版 Chrome 使用的 Feature-Policy，仅直播页下发，兼容仍读取旧标头的浏览器。
LIVE_MIC_FEATURE_POLICY = "microphone 'self'"


def _is_live_path(path):
    return path == '/live' or path.startswith('/live/')


def _permissions_policy(path):
    """按请求路径返回 Permissions-Policy（直播页放行麦克风）。"""
    if _is_live_path(path):
        return LIVE_MIC_PERMISSIONS_POLICY
    return PERMISSIONS_POLICY


# ---------------------------------------------------------------------------
# 网页地图内嵌放行（frame-src 动态扩展）
# ---------------------------------------------------------------------------
# 「外部链接 → 卫星地图地址」(MAP_URL) 可在系统设置面板中热改，网页地图页会把它
# 内嵌到 iframe 中展示。基础 CSP 的 frame-src 仅放行 'self'，会拦截外部地图，
# 故这里按需把该地址的源（scheme://host[:port]）追加进 frame-src。
# 编译结果按源缓存，设置值变化（源不同）时才重新拼接，避免每次请求重复字符串处理。
_csp_frame_cache = {}
_csp_frame_cache_lock = threading.Lock()


def _map_frame_origin() -> str:
    """返回「卫星地图地址」的源，用于放行 iframe 内嵌；非法/为空时返回空串。"""
    try:
        from config import get_config_value, MAP_URL
        url = (get_config_value('MAP_URL', MAP_URL) or '').strip()
    except Exception:
        return ''
    if not url:
        return ''
    try:
        parsed = urlparse(url)
    except Exception:
        return ''
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return ''
    return f'{parsed.scheme}://{parsed.netloc}'


def _csp_with_map_frame() -> str:
    """返回放行了网页地图源的 CSP；无需放行时直接返回基础策略。"""
    origin = _map_frame_origin()
    if not origin:
        return CSP_POLICY
    with _csp_frame_cache_lock:
        cached = _csp_frame_cache.get(origin)
    if cached:
        return cached
    # 同时更新 frame-src 与 child-src（后者是老浏览器不支持 frame-src 时的回退）
    policy = CSP_POLICY.replace("child-src 'self' blob:;", f"child-src 'self' blob: {origin};")
    policy = policy.replace("frame-src 'self';", f"frame-src 'self' {origin};")
    with _csp_frame_cache_lock:
        _csp_frame_cache[origin] = policy
    return policy


# HSTS：一年 + 含子域。preload 需要官方站点登记，故不写入以免难以撤销。
HSTS_POLICY = "max-age=31536000; includeSubDomains"


def _set_security_headers(response):
    """为每个响应统一写入安全标头（after_request 钩子）。

    放在 after_request 而非 before_request：即使请求被提前终止（404/403 错误页、
    公共文件命中）也能完整下发标头；使用 setdefault 保留个别路由自定义的标头。
    """
    # ---- 基础防护：防 MIME 嗅探 / 防点击劫持 / 防 Referer 泄露 ----
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')

    # ---- 浏览器功能权限（直播页强制放行麦克风，其余页面默认拒绝） ----
    # 直播页直接赋值而不是 setdefault：避免上游/其他中间件已写入 microphone=()
    # 时无法覆盖，导致实时录音被权限策略拦截。
    if _is_live_path(request.path):
        response.headers['Permissions-Policy'] = LIVE_MIC_PERMISSIONS_POLICY
        response.headers.setdefault('Feature-Policy', LIVE_MIC_FEATURE_POLICY)
    else:
        response.headers.setdefault('Permissions-Policy', PERMISSIONS_POLICY)
        response.headers.setdefault('Feature-Policy', LIVE_MIC_FEATURE_POLICY)

    # ---- 跨源隔离 ----
    response.headers.setdefault('Cross-Origin-Opener-Policy', 'same-origin')

    # ---- 内容安全策略（frame-src 按配置的网页地图地址动态放行） ----
    response.headers.setdefault('Content-Security-Policy', _csp_with_map_frame())

    # ---- HTML 页面禁用缓存：避免浏览器 / 反向代理返回旧页面，
    #      导致「浏览量、状态等刷新后不变化」的假象（静态资源不受影响） ----
    if (response.mimetype or '').startswith('text/html'):
        response.headers.setdefault(
            'Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0'
        )

    # ---- 强制 HTTPS：仅 HTTPS 请求下发，避免 HTTP 部署被强制升级而无法访问 ----
    if request.is_secure:
        response.headers.setdefault('Strict-Transport-Security', HSTS_POLICY)

    # ---- 私有页面禁止收录：与模板 meta robots 双重保障 ----
    from core.seo import is_private_path
    if is_private_path(request.path):
        response.headers.setdefault('X-Robots-Tag', 'noindex, nofollow')

    return response


def _read_scan_body():
    """读取请求体用于攻击扫描（仅文本类且 ≤1MB）。

    避免对 multipart 大文件上传做全文扫描：二进制内容易误报且损耗性能；
    文本类内容（表单/JSON）只取高置信度特征匹配（见 security_scanner.BODY_PATTERNS）。
    """
    if request.method not in ('POST', 'PUT', 'PATCH'):
        return ''
    content_length = request.content_length or 0
    if content_length <= 0 or content_length > 1024 * 1024:
        return ''
    content_type = (request.content_type or '').split(';')[0].strip().lower()
    if content_type not in ('application/x-www-form-urlencoded', 'application/json', 'text/plain'):
        return ''
    try:
        # get_data 会缓存读取结果，不影响后续 request.form / get_json 解析
        return request.get_data(cache=True).decode('utf-8', 'ignore')
    except Exception:
        return ''


def register_hooks(app, try_serve_public):
    """注册所有请求钩子。

    Args:
        app: Flask 应用实例
        try_serve_public: 公共文件服务函数（由 routes.public 提供）
    """

    @app.before_request
    def access_log_start_hook():
        """记录请求开始时间（仅在访问日志抓取开启时）。

        放在所有业务钩子之前，保证即使请求随后被防火墙拦截，
        after_request 也能记录到这次访问。
        """
        from services.access_log import is_capturing
        if is_capturing():
            g._access_log_started = time.perf_counter()

    @app.before_request
    def ip_ban_check_hook():
        """IP 封禁兜底检查：被封 IP 直接断开，不产生页面。

        WSGI 门禁（FirewallWSGIWrapper）已拦截绝大多数被封 IP 的请求；
        此钩子仅在 werkzeug 开发服务器等无 WSGI 门禁的环境下生效，
        不渲染页面、不查询额外数据，直接返回空 403 断开连接。
        防火墙成功拦截返回 403 属预期行为，不写任何日志。
        """
        from services.firewall import is_banned
        ip = get_client_ip()
        banned, _reason = is_banned(ip)
        if banned:
            # 不能带 Connection: close —— 逐跳标头被 PEP 3333 禁止，Waitress 会
            # 抛 AssertionError。返回空 403 即可，不产生任何页面内容。
            return '', 403

    @app.before_request
    def suspicious_request_check_hook():
        """可疑访问拦截：命中攻击特征（SQL 注入/XSS/路径穿越/命令注入/敏感文件与扫描器探测/恶意扫描 UA）时拦截并自动封禁。

        紧跟在 IP 封禁检查之后；总开关与各攻击类型子开关、封禁时长在
        管理后台 → 系统设置中配置（见 config.py 的 SUSPICIOUS_BLOCK_*）。
        """
        from config import get_config_value, SUSPICIOUS_BLOCK_ENABLED
        if not get_config_value('SUSPICIOUS_BLOCK_ENABLED', SUSPICIOUS_BLOCK_ENABLED):
            return None
        # 静态资源不走攻击扫描（纯文件内容，无注入面，节省每请求开销）
        if request.path.startswith('/static/'):
            return None

        from services.security import scan_request
        from services.firewall import ban_suspicious_ip
        from core.errors import render_error_page
        attack_type, matched = scan_request(
            path=request.path,
            query_string=request.query_string.decode('utf-8', 'ignore'),
            body=_read_scan_body(),
            user_agent=request.headers.get('User-Agent', ''),
        )
        if attack_type:
            ip = get_client_ip()
            # 防火墙成功拦截（返回 403）不写日志；实际封禁动作由 ban_suspicious_ip 内部记录
            ban_suspicious_ip(ip, attack_type, matched)
            return render_error_page(
                403, 'Forbidden',
                '请求包含可疑内容，已被拦截。',
                '请立刻停止攻击行为，否则将被封禁 IP。',
                'shield-alert',
            ), 403
        return None

    @app.before_request
    def api_firewall_hook():
        """API 防火墙：接口调用频率限制（默认每 IP 每分钟 60 次）。

        计数由防火墙内存缓存维护，超限时直接返回 429 JSON（不进入业务逻辑）。
        白名单 IP 与本地回环不受限制；非 API 请求不做任何处理。
        """
        from services.firewall.api_guard import guard_api_request
        resp = guard_api_request()
        if resp is not None:
            return resp
        return None

    @app.before_request
    def api_limit_reset_hook():
        """页面刷新清空 API 限流：普通页面请求（非 API）重置该 IP 的 API 计数。

        满足「到达限制后防火墙封禁 API，但刷新后即可继续调用」的行为要求。
        """
        from services.firewall.api_guard import is_api_request, reset_api_limit
        if is_api_request(request):
            return None
        # 仅对浏览器页面导航（Accept 含 text/html）重置，避免爬虫/接口误触发
        accept = request.headers.get('Accept', '') or ''
        if 'text/html' not in accept:
            return None
        ip = get_client_ip()
        if ip:
            reset_api_limit(ip)
        return None

    @app.before_request
    def csrf_check_hook():
        """全站 CSRF 防护（除 /api/* 外所有 POST/PUT/DELETE/PATCH 请求）。"""
        from core.csrf import csrf_protect
        csrf_protect()

    @app.before_request
    def www_canonical_redirect_hook():
        """把 www 与非 www 的重复域名 301 到 SITE_URL 配置的规范域名。"""
        if request.method not in ('GET', 'HEAD'):
            return None
        if request.path.startswith('/api'):
            return None
        from config import get_config_value
        site_url = str(get_config_value('SITE_URL', '') or '').strip()
        parsed = urlparse(site_url)
        configured = parsed.netloc.lower()
        host = request.host.lower()
        if not configured or host == configured:
            return None
        if host != 'www.' + configured and 'www.' + host != configured:
            return None
        target = f'{parsed.scheme or request.scheme}://{configured}{request.path}'
        if request.query_string:
            target += '?' + request.query_string.decode('utf-8', 'ignore')
        return redirect(target, code=301)

    @app.before_request
    def trailing_slash_redirect_hook():
        """把带尾部斜杠的页面地址 301 跳转到无斜杠规范地址。

        Flask 路由默认不带尾部斜杠，访问 ``/music/`` 会直接 404；搜索引擎
        若抓取到这类地址会得到错误页，表现为「页面缺少 meta description」。
        仅在去掉斜杠后确实存在路由时跳转，避免误伤静态目录与自定义路径。
        """
        path = request.path
        if request.method not in ('GET', 'HEAD') or len(path) <= 1 or not path.endswith('/'):
            return None
        if path.startswith(('/static', '/uploads', '/media', '/api', '/admin')):
            return None
        trimmed = path.rstrip('/')
        try:
            app.url_map.bind(request.host).match(trimmed, method=request.method)
        except Exception:
            return None
        target = trimmed
        if request.query_string:
            target += '?' + request.query_string.decode('utf-8', 'ignore')
        return redirect(target, code=301)

    @app.before_request
    def serve_public_files_hook():
        """优先检查公共静态文件，避免与蓝图路由冲突。"""
        path = request.path
        if _should_skip_public_serve(path):
            return None
        try:
            resp = try_serve_public(path.lstrip('/'))
            if resp is not None:
                return resp
        except HTTPException:
            raise
        except Exception:
            pass
        return None

    @app.after_request
    def access_log_record_hook(response):
        """请求结束后写入访问日志（仅在抓取开启时）。

        记录方法、路径、状态码、耗时、来源 IP、用户与会话信息；
        静态资源与抓取页自身的 SSE 长连接由服务层过滤。
        """
        started = getattr(g, '_access_log_started', None)
        if started is None:
            return response
        try:
            from services.access_log import record_access, should_capture_request
            path = request.path
            if should_capture_request(path, request.method):
                record_access(
                    ip=get_client_ip(),
                    method=request.method,
                    path=path,
                    query_string=request.query_string.decode('utf-8', 'ignore'),
                    status=response.status_code,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    user_id=session.get('user_id') or 0,
                    username=session.get('username') or '',
                    user_agent=request.headers.get('User-Agent', ''),
                    referer=request.headers.get('Referer', ''),
                )
        except Exception:
            # 访问日志写入失败不能影响正常响应
            pass
        return response

    # 统一为所有响应写入安全标头（在 before_request 之后注册，顺序无关紧要）
    app.after_request(_set_security_headers)