import os
import sys

from dotenv import load_dotenv

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
# 本地开发配置写在项目根目录 .env；系统环境变量优先，不会被文件覆盖。
load_dotenv(os.path.join(APP_ROOT, '.env'), override=False)

DB_PATH = os.path.join(APP_ROOT, 'uploads', 'db', 'site.db')
UPLOAD_DIR = os.path.join(APP_ROOT, 'uploads')
UPLOAD_SITEMAP_DIR = os.path.join(UPLOAD_DIR, 'sitemap')
UPLOAD_MUSIC_DIR = os.path.join(UPLOAD_DIR, 'music')
UPLOAD_BACKGROUNDS_DIR = os.path.join(UPLOAD_DIR, 'backgrounds')
# 音频直播目录：uploads/live/<直播ID>/（HLS 播放列表与分片）
UPLOAD_LIVE_DIR = os.path.join(UPLOAD_DIR, 'live')
# 服务器指南目录：uploads/guides/<指南ID>/guide.md + assets/（指南资源，如视频）
UPLOAD_GUIDES_DIR = os.path.join(UPLOAD_DIR, 'guides')

# 大喇叭音频：允许上传的音频格式（上传后由 ffmpeg 转码为 HLS/m3u8）
MUSIC_ALLOWED_EXTENSIONS = {'mp3', 'wav', 'ogg', 'm4a', 'flac', 'mp4'}
MAX_CONTENT_LENGTH = 100 * 1024 * 1024

# 音频上传大小限制（字节），默认 100MB
AUDIO_MAX_BYTES = 100 * 1024 * 1024

# ---------------------------------------------------------------------------
# 服务器指南资源（视频等）
# ---------------------------------------------------------------------------

# 每个指南的全部资源（assets/ 目录内所有文件）合计上限，默认 50MB
GUIDE_RESOURCE_MAX_BYTES = 50 * 1024 * 1024

# 指南允许上传的视频格式
GUIDE_VIDEO_EXTENSIONS = {'mp4', 'webm', 'ogv', 'ogg', 'mov', 'm4v'}

# 指南视频上传后统一转码为 H.264 / MP4 的最长等待秒数
GUIDE_VIDEO_TRANSCODE_TIMEOUT = 600

# 大喇叭音频：ffmpeg / ffprobe 可执行文件位置
# Windows：使用 uploads/ffmpeg/ 下的 ffmpeg.exe / ffprobe.exe
#          （放在 uploads/ 内，一键更新不会覆盖或删除；文件缺失时回退系统 PATH）
# Linux/macOS：直接使用系统 PATH 中的 ffmpeg / ffprobe
FFMPEG_DIR = os.path.join(UPLOAD_DIR, 'ffmpeg')
if sys.platform.startswith('win'):
    FFMPEG_BIN = os.path.join(FFMPEG_DIR, 'ffmpeg.exe')
    if not os.path.isfile(FFMPEG_BIN):
        FFMPEG_BIN = 'ffmpeg'
    FFPROBE_BIN = os.path.join(FFMPEG_DIR, 'ffprobe.exe')
    if not os.path.isfile(FFPROBE_BIN):
        FFPROBE_BIN = 'ffprobe'
else:
    FFMPEG_BIN = 'ffmpeg'
    FFPROBE_BIN = 'ffprobe'

# ffmpeg 音频转码的线程数：0 = 自动按 CPU 核数，1 = 单线程（降级）
# 注意：每个上传任务都是独立 ffmpeg 子进程、独立输出目录，互不共享文件，
# 多用户同时上传时天然并行，不会出现「文件正在使用」冲突。
FFMPEG_THREADS = int(os.environ.get('FFMPEG_THREADS', '0'))

# ---------------------------------------------------------------------------
# 音频直播
# ---------------------------------------------------------------------------
# 每个账号最多同时开启的「循环播放音频」直播数量（默认 5）
# 实时录音直播固定每人最多 1 个，不随此项变化。
LIVE_MAX_LOOP_PER_USER = 5

# 用户图片（头像/背景）最大字节数
USER_IMAGE_MAX_BYTES = 10 * 1024 * 1024

# 当前指定的管理员账号列表（逗号分隔，大小写不敏感）。
# 每次启动时确保这些账号为管理员，但不会移除其他管理员权限。
PRIMARY_ADMIN_USERNAMES = ['LunSir', 'kute_mc[库禾]']

# Session 密钥：优先从环境变量 SECRET_KEY 读取，未设置时使用默认值
SECRET_KEY = os.environ.get('SECRET_KEY') or 'mc_server_site_random_secret_key_2024'
REGISTER_VERIFY_CODE = 'binhai_xz'

# ---------------------------------------------------------------------------
# 自动维护配置（数据备份 + 日志自动清理）
# ---------------------------------------------------------------------------

# 备份根目录默认值：支持绝对路径或相对路径（相对路径基于项目根目录 APP_ROOT 解析）。
# 默认 ../bhxz_backups 表示「项目根目录的上一级」下的 bhxz_backups 文件夹。
# 运行时可通过管理后台「系统设置」或「自动维护」面板热修改（配置键 BACKUP_DIR）。
BACKUP_DIR_DEFAULT = os.path.normpath(os.path.join(APP_ROOT, '..', 'bhxz_backups'))

# 备份文件存放目录（zip 压缩包存储目录）。此常量仅作为启动期默认值与导入兼容，
# 实际使用请调用 get_backup_dir() / get_uploads_backup_dir() 以支持运行时热重载。
BACKUP_DIR = os.environ.get('BACKUP_DIR') or BACKUP_DIR_DEFAULT

# /uploads/ 全量数据备份目录（备份根目录下的 uploads 子目录）
UPLOADS_BACKUP_DIR = os.path.join(BACKUP_DIR, 'uploads')


def get_backup_dir() -> str:
    """解析备份根目录（支持绝对/相对路径，运行时热重载）。

    - 绝对路径：直接使用
    - 相对路径：基于项目根目录 APP_ROOT 解析
    - 未配置时回退到默认值 ../bhxz_backups
    """
    val = get_config_value('BACKUP_DIR', BACKUP_DIR_DEFAULT)
    val = str(val or '').strip()
    if not val:
        val = BACKUP_DIR_DEFAULT
    p = os.path.expanduser(val)
    if not os.path.isabs(p):
        p = os.path.join(APP_ROOT, p)
    return os.path.normpath(p)


def get_uploads_backup_dir() -> str:
    """解析 /uploads/ 全量数据备份目录（备份根目录下的 uploads 子目录）。"""
    return os.path.join(get_backup_dir(), 'uploads')

# 备份文件名格式（使用 strftime 占位符，将被替换为当前时间）
# 例: backup_%Y%m%d_%H%M%S.zip -> backup_20240115_030000.zip
BACKUP_FILENAME_FORMAT = 'backup_%Y%m%d_%H%M%S.zip'

# 自动备份时间（24小时制 HH:MM 格式字符串），默认每天凌晨 3 点
BACKUP_SCHEDULED_TIME = '03:00'

# 自动备份保留的最大份数（超出后删除最旧的备份），设为 0 表示不限制
MAX_BACKUPS = 30

# 备份执行超时时间（秒），防止备份过程卡住
BACKUP_TIMEOUT = 3600  # 1 小时

# 信任代理白名单列表（仅当 request.remote_addr 在此列表中时，才读取代理头部获取真实 IP）
TRUSTED_PROXIES = []

# UUID 音频目录：启用后上传音频文件使用 UUID 命名目录而非原始文件名
MUSIC_UUID_DIR = True

# ===========================================================================
# 安全配置
# ---------------------------------------------------------------------------

# 登录会话过期时间（秒），默认 7 天
SESSION_LIFETIME = 604800

# 登录失败锁定次数（超过后锁定账户）
MAX_LOGIN_ATTEMPTS = 5

# 当前浏览器连续登录失败达到此次数后，才要求输入图形验证码
LOGIN_CAPTCHA_THRESHOLD = 3

# 多久没有再次失败后，清除当前浏览器的验证码触发状态（秒）
LOGIN_CAPTCHA_RESET_SECONDS = 1800

# 登录失败锁定时间（秒），默认 30 分钟
LOGIN_LOCKOUT_TIME = 1800

# ---------------------------------------------------------------------------
# 防火墙配置（IP 封禁与白名单）
# ---------------------------------------------------------------------------

# IP 封禁白名单（逗号分隔），白名单内的 IP 不会被封禁（手动封禁与自动封禁均跳过）
FIREWALL_WHITELIST = [ip.strip() for ip in os.environ.get('FIREWALL_WHITELIST', '112.82.136.172').split(',') if ip.strip()]

# IPv6 访问拦截开关：开启后所有 IPv6 连接（除 ::1 本地回环外）直接断开
IPV6_BLOCK_ENABLED = os.environ.get('IPV6_BLOCK_ENABLED', '0').lower() in ('1', 'true', 'yes', 'on')

# 自动 IP 封禁总开关：开启后，触发限流的可疑操作将自动封禁对应 IP
AUTO_BAN_ENABLED = os.environ.get('AUTO_BAN_ENABLED', '1').lower() in ('1', 'true', 'yes', 'on')

# 自动封禁时长（分钟），0 表示永久封禁；可在管理后台 → 系统设置中热更新
AUTO_BAN_DURATION_MINUTES = int(os.environ.get('AUTO_BAN_DURATION_MINUTES', '30'))

# 各可疑操作自动封禁子开关（与 SETTINGS_REGISTRY 中同名设置对应）
AUTO_BAN_LOGIN_ENABLED = True
AUTO_BAN_REGISTER_ENABLED = True
AUTO_BAN_EMAIL_ENABLED = True
AUTO_BAN_FORGOT_PASSWORD_ENABLED = True

# 屡教不改：在 AUTO_BAN_OFFENSE_WINDOW_HOURS 小时内被自动封禁达到该次数即升级为永久封禁
# 0 表示关闭此功能（保持原有行为）
AUTO_BAN_PERMANENT_AFTER = int(os.environ.get('AUTO_BAN_PERMANENT_AFTER', '0'))

# 违规记录的有效时间窗口（小时），超过后重新累计
AUTO_BAN_OFFENSE_WINDOW_HOURS = int(os.environ.get('AUTO_BAN_OFFENSE_WINDOW_HOURS', '24'))

# 发布内容注入检测总开关：开启后，用户发布的指南/建筑等包含 XSS/HTML/JS 注入的内容将被拦截
# 首次拦截仅拒绝发布，累计 2 次后自动封禁账号；可在管理后台 → 系统设置中热更新
CONTENT_INJECTION_BAN_ENABLED = os.environ.get('CONTENT_INJECTION_BAN_ENABLED', '1').lower() in ('1', 'true', 'yes', 'on')

# 内容注入封禁时长（分钟），0 表示永久封禁；可在管理后台 → 系统设置中热更新
CONTENT_INJECTION_BAN_DURATION_MINUTES = int(os.environ.get('CONTENT_INJECTION_BAN_DURATION_MINUTES', '30'))

# ---------------------------------------------------------------------------
# 可疑访问拦截配置
# ---------------------------------------------------------------------------

# 可疑访问拦截总开关：开启后，命中攻击特征（SQL 注入/XSS/路径穿越/命令注入/敏感文件与扫描器探测/恶意 UA）的请求将被拦截并自动封禁来源 IP
SUSPICIOUS_BLOCK_ENABLED = os.environ.get('SUSPICIOUS_BLOCK_ENABLED', '1').lower() in ('1', 'true', 'yes', 'on')

# 可疑访问封禁时长（分钟），0 表示永久封禁；可在管理后台 → 系统设置中热更新
SUSPICIOUS_BLOCK_DURATION_MINUTES = int(os.environ.get('SUSPICIOUS_BLOCK_DURATION_MINUTES', '60'))

# 各攻击类型拦截子开关（与 SETTINGS_REGISTRY 中同名设置对应）
SUSPICIOUS_BLOCK_SQLI_ENABLED = True
SUSPICIOUS_BLOCK_XSS_ENABLED = True
SUSPICIOUS_BLOCK_PATH_TRAVERSAL_ENABLED = True
SUSPICIOUS_BLOCK_COMMAND_INJECTION_ENABLED = True
SUSPICIOUS_BLOCK_SENSITIVE_PROBE_ENABLED = True
SUSPICIOUS_BLOCK_MALICIOUS_UA_ENABLED = True

# ---------------------------------------------------------------------------
# DDoS 攻击防护配置（services/firewall 高性能防火墙）
# ---------------------------------------------------------------------------

# DDoS 防护总开关：开启后按检测强度统计单位窗口内请求数，超阈值自动封禁 IP
DDOS_GUARD_ENABLED = os.environ.get('DDOS_GUARD_ENABLED', '1').lower() in ('1', 'true', 'yes', 'on')

# 检测强度（low / medium / high）：low=300 次/10秒，medium=150 次/10秒，high=80 次/10秒
DDOS_GUARD_INTENSITY = os.environ.get('DDOS_GUARD_INTENSITY', 'medium')

# 检测窗口（秒），与强度预设共同决定封禁触发条件
DDOS_GUARD_WINDOW_SECONDS = 10

# 首次检测到 DDoS 的限时封禁时长（分钟），0 表示直接永久封禁
DDOS_GUARD_BAN_MINUTES = int(os.environ.get('DDOS_GUARD_BAN_MINUTES', '30'))

# 屡教不改：在 DDOS_GUARD_OFFENSE_WINDOW_HOURS 小时内触发达到该次数即永久封禁
DDOS_GUARD_PERMANENT_AFTER = int(os.environ.get('DDOS_GUARD_PERMANENT_AFTER', '3'))

# 违规记录的有效时间窗口（小时），超过后重新累计
DDOS_GUARD_OFFENSE_WINDOW_HOURS = int(os.environ.get('DDOS_GUARD_OFFENSE_WINDOW_HOURS', '24'))

# ---------------------------------------------------------------------------
# API 防火墙（接口调用频率限制）
# ---------------------------------------------------------------------------

# API 限流总开关：开启后所有 API/AJAX 请求按 IP 计数，超过阈值即封禁 API
API_RATE_LIMIT_ENABLED = os.environ.get('API_RATE_LIMIT_ENABLED', '1').lower() in ('1', 'true', 'yes', 'on')

# API 调用上限（每个窗口内允许的调用次数），默认每分钟 60 次
API_RATE_LIMIT_PER_MINUTE = int(os.environ.get('API_RATE_LIMIT_PER_MINUTE', '60'))

# API 限流窗口长度（秒），默认 60 秒
API_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get('API_RATE_LIMIT_WINDOW_SECONDS', '60'))

# ---------------------------------------------------------------------------
# 邮件 SMTP 配置
# ---------------------------------------------------------------------------

# 是否启用邮件功能（总开关，关闭后所有邮件通知和邮箱验证码均不发送）
EMAIL_ENABLED = False

# 注册时是否要求邮箱验证码
REGISTER_EMAIL_VERIFY = False

# SMTP 服务器地址（如 smtp.qq.com）
SMTP_HOST = ''

# SMTP 端口（SSL 默认 465，STARTTLS 默认 587）
SMTP_PORT = 465

# 是否使用 SSL
SMTP_SSL = True

# 是否使用 STARTTLS
SMTP_STARTTLS = False

# SMTP 用户名（邮箱地址）
SMTP_USER = ''

# SMTP 密码（授权码）
SMTP_PASSWORD = ''

# 发件人显示名称
SMTP_SENDER_NAME = '滨海小镇'

# ---------------------------------------------------------------------------
# 服务器配置
# ---------------------------------------------------------------------------

# 服务器主机地址
SERVER_HOST = '0.0.0.0'

# 服务器端口
SERVER_PORT = 5000

# 是否开启调试模式
DEBUG_MODE = False

# Waitress 服务器工作线程数上限
#   > 0：直接作为处理请求的工作线程数（越大越能扛慢连接/高并发，默认 100）
#   = 0：不限制，按 CPU 核数与可用内存智能推算
# 修改后即时热加载（无需重启服务器）。
WAITRESS_THREADS = 100

# ---------------------------------------------------------------------------
# 目录准备
# ---------------------------------------------------------------------------

os.makedirs(os.path.join(UPLOAD_DIR, 'db'), exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(UPLOAD_SITEMAP_DIR, exist_ok=True)
os.makedirs(UPLOAD_MUSIC_DIR, exist_ok=True)
os.makedirs(UPLOAD_BACKGROUNDS_DIR, exist_ok=True)
os.makedirs(UPLOAD_LIVE_DIR, exist_ok=True)
os.makedirs(UPLOAD_GUIDES_DIR, exist_ok=True)
os.makedirs(UPLOADS_BACKUP_DIR, exist_ok=True)
# 注：自定义备份目录（相对/绝对）在运行时由 services/backup/manager 首次使用时创建，
# 不在导入期调用 get_config_value（其定义位于本文件末尾，避免导入期 NameError）。


# ---------------------------------------------------------------------------
# 列表分页配置
# ---------------------------------------------------------------------------
# 各列表每次加载的条数。仅可通过「管理中心 → 系统设置」或本文件修改，
# 前端调用 API 时传入的参数一律被忽略，无法改变获取数量。

# 公共建筑列表每页数量
BUILDINGS_PER_PAGE = 5

# 公共建筑评论每页数量
BUILDING_COMMENTS_PER_PAGE = 10

# 大喇叭音频列表每页数量
MUSIC_PER_PAGE = 5

# 服务器指南列表每页数量
GUIDES_PER_PAGE = 5

# 后台背景图片列表每页数量
BACKGROUNDS_PER_PAGE = 5

# 后台游戏账号申请列表每页数量
GAME_ACCOUNTS_PER_PAGE = 5

# ---------------------------------------------------------------------------
# 外部链接配置
# ---------------------------------------------------------------------------

# 卫星地图地址
MAP_URL = 'https://map.bhxz.tw.kg'

# QQ 群链接
QQ_GROUP_URL = (
    'https://qun.qq.com/universal-share/share?ac=1'
    '&authKey=rMtk0BTqbTh2Dx%2BwtNX3GwhYs4NEZDPuKTO0UBHc6X2r55iPkda3lmuA9Styubor'
    '&busi_data=eyJncm91cENvZGUiOiI1OTY3OTQxMTIiLCJ0b2tlbiI6IkNUajRvZ0NJQ1dzQ3lZb0FBSzdRSElFQXdqOWZaZy9QSFRlajhuMGpIeUU5bkNyQnA1WGloQW0zcFVReXJpakoiLCJ1aW4iOiIzODQ2NDE1NDczIn0%3D'
    '&data=U8tnRnk8Yo1OQFedRkDUVccnyfIRXgZja1nQxv60UTRAphySRL7G3XPXtqrubu0Th2TJ4Q_l-BgqRjikCRI5_Q'
    '&svctype=4&tempid=h5_group_info'
)

# ---------------------------------------------------------------------------
# 设置注册表 —— 定义哪些配置可以通过管理后台在线编辑
# ---------------------------------------------------------------------------

# 每个条目: (key, default_value, type, label, description, category)
# type: 'int', 'float', 'str', 'bool', 'select', 'time'
SETTINGS_REGISTRY = [
    # 日志
    ('LOG_LEVEL', 'INFO', 'select', '日志输出等级', '控制日志输出级别，可选：DEBUG（调试）, INFO（信息）, WARNING（警告）, ERROR（错误）, CRITICAL（严重）', '日志'),
    ('LOG_CONSOLE_ENABLED', True, 'bool', '打印日志到终端', '开启后全局日志会同步打印到控制台；关闭后仅在日志文件与后台日志页可见。模块单独日志默认不打印，若在「日志页面 → 日志设置」中开启某模块的「全局」则随本开关一起打印', '日志'),
    # 模块单独日志的「是否落盘 / 是否并入全局日志」不在此处维护，
    # 统一在「日志页面 → 日志设置」按模块配置（写入 LOG_MODULE_<名称>_STORE / _GLOBAL）

    # 自动维护（数据备份 + 日志自动清理）
    ('BACKUP_DIR', '../bhxz_backups', 'str', '备份目录', '备份文件存放根目录，支持绝对路径或相对路径（相对路径基于网站根目录解析）。默认 ../bhxz_backups。更改后新备份将写入新目录。', '自动维护'),
    ('BACKUP_SCHEDULED_TIME', '03:00', 'time', '自动维护时间', '每天自动执行数据备份与日志清理的时间（HH:MM 格式）', '自动维护'),
    ('MAX_BACKUPS', 30, 'int', '最大备份保留数', '超出后自动删除最旧的备份，0 表示不限制', '自动维护'),
    ('BACKUP_TIMEOUT', 3600, 'int', '维护超时（秒）', '维护任务执行超时时间，防止备份过程卡住', '自动维护'),

# Sitemap
    ('SITEMAP_REFRESH_TIME', '03:00', 'time', 'Sitemap 刷新时间', '站点地图每天自动刷新的时间（HH:MM 格式）', 'Sitemap'),
    ('SITE_URL', 'http://localhost:5000', 'str', '站点域名', 'Sitemap 中使用的完整域名（含协议和端口，如 https://bhxz.tw.kg）', 'Sitemap'),
    ('BING_SITE_VERIFICATION', '', 'str', 'Bing 站点验证码', 'Bing Webmaster Tools 添加站点时提供的 msvalidate.01 值；填写后全站 <head> 输出验证 meta 标签，便于完成站点所有权验证', 'Sitemap'),
    ('SITEMAP_DOMAINS', '', 'str', 'Sitemap 多域名列表', '每行一个完整域名（含协议，如 https://bhxz.tw.kg）。刷新时自动为每个域名生成独立的 sitemap.xml。留空仅使用上方的站点域名。', 'Sitemap'),
    ('ROBOTS_POLICY', 'all', 'select', '搜索引擎爬虫策略', 'robots.txt 的爬虫访问策略，与 Sitemap 配合使用。可选：all（允许所有爬虫）, home（仅允许主页爬虫）, none（禁止所有爬虫）', 'Sitemap'),

    # IndexNow 主动推送
    ('INDEXNOW_ENABLED', False, 'bool', '启用 IndexNow', '开启后可将站点公开 URL 推送给搜索引擎（Bing / Yandex 等）加快收录；关闭后不会自动或手动提交', 'IndexNow'),
    ('INDEXNOW_KEY', '', 'str', 'IndexNow Key', 'IndexNow 校验 Key（8~128 位字母、数字或短横线）。留空时系统会在启动后自动生成；也可在「IndexNow 推送」页面重新生成', 'IndexNow'),
    ('INDEXNOW_AUTO_SUBMIT', True, 'bool', '每日自动推送', '开启后每天在下方设定时间自动提交全部公网域名的公开 URL（需先启用 IndexNow）', 'IndexNow'),
    ('INDEXNOW_SUBMIT_TIME', '03:30', 'time', '自动推送时间', '每日自动推送的执行时间（HH:MM 格式），修改后热更新，无需重启', 'IndexNow'),

    # 安全
    ('SESSION_LIFETIME', 604800, 'int', '会话有效期（秒）', '登录会话过期时间，默认 7 天', '安全配置'),
    ('MAX_LOGIN_ATTEMPTS', 5, 'int', '登录失败锁定次数', '超过后临时锁定账户', '安全配置'),
    ('LOGIN_LOCKOUT_TIME', 1800, 'int', '登录锁定时间（秒）', '账户被锁定后自动解锁的时间', '安全配置'),

    # 防火墙（自动封禁开关与时长，白名单见 config.py 的 FIREWALL_WHITELIST）
    ('FIREWALL_WHITELIST', '112.82.136.172', 'str', '封禁白名单', '逗号分隔，白名单内的 IP 不会被封禁（手动封禁与自动封禁均跳过）', 'IP 封禁'),
    ('AUTO_BAN_ENABLED', True, 'bool', '自动 IP 封禁（总开关）', '开启后，触发限流的可疑操作（登录/注册/找回密码/邮箱验证码）将自动封禁对应 IP；封禁白名单 IP 不受影响', 'IP 封禁'),
    ('AUTO_BAN_DURATION_MINUTES', 30, 'int', '自动封禁时长（分钟）', '自动封禁的持续时长，到期自动解除；0 表示永久封禁', 'IP 封禁'),
    ('AUTO_BAN_PERMANENT_AFTER', 0, 'int', '永久封禁触发次数', '在违规统计窗口内多次触发自动封禁达到该次数后，自动升级为永久封禁（屡教不改）；0 表示关闭此功能', 'IP 封禁'),
    ('AUTO_BAN_OFFENSE_WINDOW_HOURS', 24, 'int', '违规统计窗口（小时）', '超过该时间没有再次触发自动封禁，违规次数重新累计', 'IP 封禁'),
    ('AUTO_BAN_LOGIN_ENABLED', True, 'bool', '登录异常自动封禁', '登录请求过于频繁时自动封禁该 IP', 'IP 封禁'),
    ('AUTO_BAN_REGISTER_ENABLED', True, 'bool', '注册异常自动封禁', '注册请求过于频繁时自动封禁该 IP', 'IP 封禁'),
    ('AUTO_BAN_EMAIL_ENABLED', True, 'bool', '邮箱验证码异常自动封禁', '邮箱验证码发送过于频繁时自动封禁该 IP', 'IP 封禁'),
    ('AUTO_BAN_FORGOT_PASSWORD_ENABLED', True, 'bool', '找回密码异常自动封禁', '找回密码请求过于频繁时自动封禁该 IP', 'IP 封禁'),

    # 发布内容注入检测（发布内容包含 XSS/HTML/JS 注入时拦截，累计 2 次自动封禁账号）
    ('CONTENT_INJECTION_BAN_ENABLED', True, 'bool', '发布内容注入拦截（总开关）', '开启后，用户发布的指南/建筑等内容中包含 XSS/HTML/JS 注入的将被拦截。首次拦截仅拒绝发布，累计 2 次后自动封禁账号', '内容注入检测'),
    ('CONTENT_INJECTION_BAN_DURATION_MINUTES', 30, 'int', '内容注入封禁时长（分钟）', '累计 2 次内容注入后自动封禁账号的持续时长，到期自动解除；0 表示永久封禁', '内容注入检测'),

    # 可疑访问拦截（命中攻击特征自动封禁 IP，白名单见 config.py 的 FIREWALL_WHITELIST）
    ('SUSPICIOUS_BLOCK_ENABLED', True, 'bool', '可疑访问拦截（总开关）', '开启后，命中攻击特征（SQL 注入/XSS/路径穿越/命令注入/敏感文件与扫描器探测/恶意扫描 UA）的请求将被拦截并自动封禁来源 IP；封禁白名单 IP 不受影响', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_DURATION_MINUTES', 60, 'int', '可疑访问封禁时长（分钟）', '拦截可疑访问后自动封禁的持续时长，到期自动解除；0 表示永久封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_SQLI_ENABLED', True, 'bool', 'SQL 注入拦截', '命中 SQL 注入特征（UNION SELECT、布尔/时间盲注、系统表探测、注释符等）时拦截并自动封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_XSS_ENABLED', True, 'bool', 'XSS 跨站脚本拦截', '命中 XSS 特征（<script>、javascript:、事件属性、JS 敏感函数等）时拦截并自动封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_PATH_TRAVERSAL_ENABLED', True, 'bool', '路径穿越拦截', '命中路径穿越特征（../、%2e%2e、空字节、绝对路径探测等）时拦截并自动封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_COMMAND_INJECTION_ENABLED', True, 'bool', '命令注入拦截', '命中命令注入特征（管道/分号+系统命令、反引号、$() 命令替换等）时拦截并自动封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_SENSITIVE_PROBE_ENABLED', True, 'bool', '敏感文件/漏洞端点探测拦截', '命中敏感文件（.env、.git、phpinfo 等）或常见漏洞端点（phpMyAdmin、wp-admin 等）探测时拦截并自动封禁', '可疑访问拦截'),
    ('SUSPICIOUS_BLOCK_MALICIOUS_UA_ENABLED', True, 'bool', '恶意扫描 UA 拦截', 'User-Agent 命中已知安全扫描器（sqlmap、nikto、nuclei 等）时拦截并自动封禁', '可疑访问拦截'),

    # DDoS 防护（services/firewall 高性能防火墙，WSGI 入口先于一切逻辑拦截）
    ('DDOS_GUARD_ENABLED', True, 'bool', 'DDoS 防护（总开关）', '开启后按检测强度统计单位时间窗口内请求数，超阈值自动封禁来源 IP（限时封禁，屡教不改升级永久封禁）；封禁白名单 IP 不受影响', 'DDoS 防护'),
    ('DDOS_GUARD_INTENSITY', 'medium', 'select', '检测强度', '检测窗口为 10 秒，强度越高越严格。可选：low（宽松，300 次/10秒）, medium（中等，150 次/10秒）, high（严格，80 次/10秒）', 'DDoS 防护'),
    ('DDOS_GUARD_BAN_MINUTES', 30, 'int', '首次封禁时长（分钟）', '首次检测到 DDoS 行为的限时封禁时长，到期自动解除；0 表示直接永久封禁', 'DDoS 防护'),
    ('DDOS_GUARD_PERMANENT_AFTER', 3, 'int', '永久封禁触发次数', '在违规记录时间窗口内多次触发 DDoS 达到该次数后，自动升级为永久封禁（屡教不改）', 'DDoS 防护'),
    ('DDOS_GUARD_OFFENSE_WINDOW_HOURS', 24, 'int', '违规记录时间窗口（小时）', '超过该时间没有再次触发 DDoS，违规次数重新累计', 'DDoS 防护'),

    # API 防火墙（接口调用频率限制，计数由防火墙内存缓存维护）
    ('API_RATE_LIMIT_ENABLED', True, 'bool', 'API 调用限流（总开关）', '开启后所有 API/AJAX 请求按 IP 计数，窗口内超过阈值即封禁该 IP 的 API 调用（返回 429）；用户刷新页面后即可继续调用', 'API 防火墙'),
    ('API_RATE_LIMIT_PER_MINUTE', 60, 'int', 'API 每分钟调用上限', '每个限流窗口内单个 IP 允许的 API 调用次数，默认 60 次', 'API 防火墙'),
    ('API_RATE_LIMIT_WINDOW_SECONDS', 60, 'int', 'API 限流窗口（秒）', 'API 调用计数的统计窗口长度，默认 60 秒；窗口结束自动解除封禁', 'API 防火墙'),

    # 邮件 SMTP
    ('EMAIL_ENABLED', False, 'bool', '启用邮件功能', '总开关，关闭后所有邮件通知和邮箱验证码均不发送', '邮件配置'),
    ('REGISTER_EMAIL_VERIFY', False, 'bool', '注册要求邮箱验证', '开启后注册需输入邮箱并接收验证码', '邮件配置'),
    ('SMTP_HOST', '', 'str', 'SMTP 服务器地址', '如 smtp.qq.com', '邮件配置'),
    ('SMTP_PORT', 465, 'int', 'SMTP 端口', 'SSL 默认 465，STARTTLS 默认 587', '邮件配置'),
    ('SMTP_SSL', True, 'bool', '使用 SSL', '是否使用 SSL 加密连接', '邮件配置'),
    ('SMTP_STARTTLS', False, 'bool', '使用 STARTTLS', '是否使用 STARTTLS 加密连接', '邮件配置'),
    ('SMTP_USER', '', 'str', 'SMTP 用户名', '发件邮箱地址', '邮件配置'),
    ('SMTP_PASSWORD', '', 'str', 'SMTP 密码/授权码', '邮箱授权码（非登录密码）', '邮件配置'),
    ('SMTP_SENDER_NAME', '滨海小镇', 'str', '发件人显示名称', '收件人看到的发件人名称', '邮件配置'),

    # 音频直播
    ('LIVE_MAX_LOOP_PER_USER', 5, 'int', '每人循环直播数量上限', '每个账号最多同时开启的「循环播放音频」直播数量，默认 5；实时录音直播固定每人最多 1 个，不受此项影响', '音频直播'),

    # 列表分页（各列表每次加载条数，仅管理员可改；用户调用 API 传入的参数一律忽略）
    ('BUILDINGS_PER_PAGE', 5, 'int', '公共建筑每页数量', '公共建筑列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),
    ('BUILDING_COMMENTS_PER_PAGE', 10, 'int', '公共建筑评论每页数量', '公共建筑评论列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),
    ('MUSIC_PER_PAGE', 5, 'int', '大喇叭音频每页数量', '公开音频列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),
    ('GUIDES_PER_PAGE', 5, 'int', '服务器指南每页数量', '服务器指南列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),
    ('BACKGROUNDS_PER_PAGE', 5, 'int', '后台背景图片每页数量', '管理后台背景图片列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),
    ('GAME_ACCOUNTS_PER_PAGE', 5, 'int', '后台账号申请每页数量', '管理后台游戏账号申请列表每次加载的条数，用户调用接口传入的参数一律被忽略', '列表分页'),

    # 指南资源（视频等）
    ('GUIDE_RESOURCE_MAX_MB', 50, 'int', '单个指南资源上限（MB）', '每个指南的 assets 目录（全部视频等资源）合计大小上限，默认 50MB；1-1024 之间，超出范围按边界值处理。修改后对新的上传立即生效（已上传资源不受影响）', '指南资源'),

    # 外部链接
    ('MAP_URL', 'https://map.bhxz.tw.kg', 'str', '卫星地图地址', '首页「卫星地图」按钮跳转、导航栏「服务器 → 网页地图」页内嵌展示的链接地址（需为 http/https 网页地址，该站点需允许被 iframe 内嵌）', '外部链接'),
    ('QQ_GROUP_URL', 'https://qun.qq.com/...', 'str', 'QQ 群链接', '首页加入 QQ 群按钮的链接地址', '外部链接'),

    # 背景图片
    ('SHOW_BACKGROUND', True, 'bool', '显示背景图片', '开启后在网站所有页面背景显示已通过的背景图片', '背景图片'),
    ('BACKGROUND_IMAGE_SIZE', 'cover', 'select', '背景图片尺寸', '设置背景图片的显示方式，可选：cover（铺满裁剪）, contain（完整显示）, auto（原始尺寸）', '背景图片'),

    # 网站图标
    ('FAVICON_ICON', 'compass', 'select', '网站图标', '设置浏览器标签页图标（favicon），可选：compass（指南针）, mountain（山峰）, star（星星）, heart（爱心）', '网站图标'),

    # 服务器
    ('SERVER_HOST', '0.0.0.0', 'str', '服务器监听地址', '服务器监听的 IP 地址，0.0.0.0 表示监听所有地址', '服务器配置'),
    ('SERVER_PORT', 5000, 'int', '服务器监听端口', '服务器监听的端口号', '服务器配置'),
    ('DEBUG_MODE', False, 'bool', '调试模式', '开启后显示详细错误信息和自动重载', '服务器配置'),
    ('WAITRESS_THREADS', 100, 'int', '服务器工作线程数', 'Waitress 处理请求的工作线程数上限；0 表示不限制（按 CPU 核数与可用内存智能推算）。修改后即时热加载，无需重启', '服务器配置'),

    # RCON（Minecraft 远程控制）
    ('RCON_HOST', '127.0.0.1', 'str', 'RCON 地址', 'Minecraft 服务器的 RCON 连接地址', 'RCON 配置'),
    ('RCON_PORT', 25575, 'int', 'RCON 端口', 'Minecraft 服务器的 RCON 端口号，默认 25575', 'RCON 配置'),
    ('RCON_PASSWORD', '', 'password', 'RCON 密码', 'Minecraft 服务器的 RCON 密码（不会明文显示）', 'RCON 配置'),

    # MC 游戏目录
    ('MC_GAME_FOLDER', '', 'str', 'MC 游戏文件夹', 'Minecraft 服务器游戏目录的绝对路径（如 /home/mc/server），用于自动发现 EasyAuth 数据库', 'RCON 配置'),

    # 网站备案
    ('SHOW_BEIAN', False, 'bool', '显示工信部/公安备案号', '开启后所有页面底部显示备案号信息', '网站备案'),
    ('ICP_BEIAN', '', 'str', '工信部备案号', '如：鄂ICP备2026045257号', '网站备案'),
    ('POLICE_BEIAN', '', 'str', '公安备案号', '如：鄂公网安备42038102000923号', '网站备案'),
    ('COPYRIGHT_YEAR', '2024', 'str', '版权年份', '网站底部版权显示的年份，如：2024', '网站备案'),
    ('COPYRIGHT_SITE_NAME', '滨海小镇', 'str', '版权站点名称', '网站底部版权显示的站点名称', '网站备案'),

    # 待审核数量限制（总量 + 单类型，0 = 不限制）
    ('MAX_PENDING_CONTENT', 5, 'int', '待审核数量限制（总量）', '用户同时处于待审核状态的内容（建筑/指南/音频/背景）总数量上限，超过后无法继续发布需要审核的内容；0 = 不限制。管理员不受此限制。', '内容审核'),
    ('MAX_PENDING_BUILDING', 0, 'int', '待审核数量限制（公共建筑）', '公共建筑单独待审核数量上限，与总量上限同时生效（先达到的先生效）；0 = 不单独限制。', '内容审核'),
    ('MAX_PENDING_GUIDE', 0, 'int', '待审核数量限制（服务器指南）', '服务器指南单独待审核数量上限，与总量上限同时生效（先达到的先生效）；0 = 不单独限制。', '内容审核'),
    ('MAX_PENDING_MUSIC', 0, 'int', '待审核数量限制（大喇叭音频）', '大喇叭音频单独待审核数量上限（含上传申请公开与私有转公开），与总量上限同时生效；0 = 不单独限制。', '内容审核'),
    ('MAX_PENDING_BACKGROUND', 0, 'int', '待审核数量限制（背景图片）', '背景图片单独待审核数量上限，与总量上限同时生效（先达到的先生效）；0 = 不单独限制。', '内容审核'),

    # 假人（BOT）
    ('BOT_PENDING_LIMIT', 2, 'int', '假人待审核上限', '每个普通用户同时处于待审核状态的假人申请数量上限，默认 2；与「待审核数量限制（总量）」同时生效，0 = 不单独限制。管理员不受限制。', '假人'),
    ('BOT_SPAWN_COMMAND', '/player {name} spawn at {x} {y} {z}', 'str', '生成假人指令模板', '审批通过时通过 RCON 执行。可用占位符：{name}（假人名称）、{x} / {y} / {z}（含小数坐标）、{bx} / {by} / {bz}（整数块坐标）。默认适配 Carpet 假人：/player {name} spawn at {x} {y} {z}', '假人'),
    ('BOT_KILL_COMMAND', '/kill {name}', 'str', '杀死假人指令模板', '到达下线时间或管理员手动下线时通过 RCON 执行。可用占位符：{name}（假人名称）。默认：/kill {name}', '假人'),
    ('BOT_SPAWN_VERIFY', True, 'bool', '生成后校验假人位置', '生成指令执行后用 `/data get entity <假人> Pos` 读取真实坐标，偏差超过 1.5 格时自动执行一次传送纠正。关闭则生成后不做校验', '假人'),
    ('BOT_TELEPORT_COMMAND', '/tp {name} {x} {y} {z}', 'str', '传送假人指令模板', '位置校验发现偏差时执行。可用占位符：{name}（假人名称）、{x} / {y} / {z}（坐标）。默认：/tp {name} {x} {y} {z}', '假人'),

    # 消息中心（官网 ↔ 群机器人，Token 认证）
    ('BOT_MESSAGE_ENABLED', False, 'bool', '启用 Bot 群消息', '开启后官网会把待发送的群消息写入队列，由 AstrBot 插件定时拉取并推送到群；关闭后不再新增消息（历史消息仍可在「消息中心」查看）', '消息中心'),
    ('BOT_MESSAGE_TOKEN', '', 'password', 'Bot 认证 Token', '机器人调用 /api/bot/messages 时的认证令牌（Authorization: Bearer <Token>）。留空表示拒绝一切调用；建议点击「生成」使用 64 位随机串', '消息中心'),
    ('BOT_SITE_URL', 'http://127.0.0.1:5000', 'str', '官网地址', 'AstrBot 插件访问官网的根地址（含协议与端口，如 http://127.0.0.1:5000）。仅用于后台展示与插件默认配置', '消息中心'),
    ('BOT_GROUP_ID', '', 'str', '默认推送群号', '消息默认推送到的群号 / 会话标识，插件未单独配置时使用此值', '消息中心'),
    ('BOT_NOTIFY_PENDING', True, 'bool', '待审核内容推送群消息（总开关）', '关闭后所有待审核类型都不再推送群消息；下方各类型开关仍可单独控制', '消息中心'),
    ('BOT_NOTIFY_GUIDE', True, 'bool', '群消息：服务器指南待审核', '指南提交 / 修改进入待审核时推送群消息', '消息中心'),
    ('BOT_NOTIFY_MUSIC', True, 'bool', '群消息：大喇叭音频待审核', '音频申请公开进入待审核时推送群消息', '消息中心'),
    ('BOT_NOTIFY_BUILDING', True, 'bool', '群消息：公共建筑待审核', '公共建筑提交进入待审核时推送群消息', '消息中心'),
    ('BOT_NOTIFY_BACKGROUND', True, 'bool', '群消息：背景图片待审核', '背景图片上传完成进入待审核时推送群消息', '消息中心'),
    ('BOT_NOTIFY_BOT', True, 'bool', '群消息：假人申请待审核', '假人申请提交进入待审核时推送群消息', '消息中心'),
    ('BOT_NOTIFY_GAME_ACCOUNT', True, 'bool', '群消息：游戏账号申请待审核', '游戏账号注册申请提交进入待审核时推送群消息', '消息中心'),
    ('BOT_MESSAGE_QUEUE_LIMIT', 200, 'int', '消息队列上限', '未发送消息最多保留的条数，超出后自动丢弃最旧的，避免机器人长时间离线时无限堆积', '消息中心'),
    ('MESSAGE_RETENTION_DAYS', 30, 'int', '消息保留天数', '消息中心（独立 DuckDB 库）中的历史消息保留天数，随自动维护定时清理；0 表示永久保留', '消息中心'),

    # 邮件通知（待审核）：与群消息通道完全独立
    ('EMAIL_NOTIFY_PENDING', True, 'bool', '待审核邮件通知（总开关）', '关闭后所有待审核类型都不再发送提醒邮件；下方各类型开关仍可单独控制', '消息中心'),
    ('EMAIL_NOTIFY_GUIDE', True, 'bool', '邮件：服务器指南待审核', '指南提交 / 修改进入待审核时给管理员发邮件', '消息中心'),
    ('EMAIL_NOTIFY_MUSIC', True, 'bool', '邮件：大喇叭音频待审核', '音频申请公开进入待审核时给管理员发邮件', '消息中心'),
    ('EMAIL_NOTIFY_BUILDING', True, 'bool', '邮件：公共建筑待审核', '公共建筑提交进入待审核时给管理员发邮件', '消息中心'),
    ('EMAIL_NOTIFY_BOT', True, 'bool', '邮件：假人申请待审核', '假人申请提交进入待审核时给管理员发邮件', '消息中心'),
    ('EMAIL_NOTIFY_GAME_ACCOUNT', True, 'bool', '邮件：游戏账号申请待审核', '游戏账号注册申请提交进入待审核时给管理员发邮件', '消息中心'),

    ]


def get_config_value(key: str, default=None):
    """获取配置值（优先从数据库读取，实现热重载）。

    此函数应在运行时调用，以获取最新的设置值。
    启动时应使用 config.py 中的默认值。
    """
    try:
        from services.settings_manager import get_setting
        return get_setting(key, default)
    except Exception:
        return default


def get_guide_resource_limit() -> int:
    """读取单个指南的资源上限（字节，运行时可热改）。

    默认值来自 ``GUIDE_RESOURCE_MAX_BYTES``；管理员可在「系统设置 → 指南资源」
    修改 ``GUIDE_RESOURCE_MAX_MB``。结果限制在 1MB ~ 1024MB。
    """
    default_mb = max(1, int(GUIDE_RESOURCE_MAX_BYTES // (1024 * 1024)))
    value = get_config_value('GUIDE_RESOURCE_MAX_MB', default_mb)
    try:
        mb = int(value)
    except (TypeError, ValueError):
        mb = default_mb
    mb = max(1, min(mb, 1024))
    return mb * 1024 * 1024


def get_live_max_loop_per_user() -> int:
    """读取每个账号可同时开启的循环直播数量（运行时可热改）。

    默认值来自 ``LIVE_MAX_LOOP_PER_USER``；管理员可在「系统设置 → 音频直播」
    或「防火墙设置」修改。结果限制在 1~50。
    """
    value = get_config_value('LIVE_MAX_LOOP_PER_USER', LIVE_MAX_LOOP_PER_USER)
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = LIVE_MAX_LOOP_PER_USER
    return max(1, min(value, 50))


def get_page_size(key: str, default: int = 5) -> int:
    """读取列表分页大小（运行时可热改），并限制在 1-100 之间。

    分页大小只能由管理员在「系统设置」或 config.py 中修改；
    各列表 API 一律忽略前端传入的分页参数，直接使用本函数返回值。
    """
    value = get_config_value(key, default)
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, 100))
