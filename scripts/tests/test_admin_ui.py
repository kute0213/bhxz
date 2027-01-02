"""管理后台模板回归测试：统一页面骨架与关键交互容器。"""

import colorsys
import re
from pathlib import Path

from flask import render_template

import app as app_module


def test_glass_bg_is_solid_color():
    """磨砂底色必须是纯色：渐变→纯色的 hover 过渡会闪成透明磨砂玻璃。"""
    css = (Path(__file__).resolve().parents[2] / 'static/css/base.css').read_text(encoding='utf-8')
    match = re.search(r'--glass-bg:\s*([^;]+);', css)
    assert match, '未找到 --glass-bg 变量'
    value = match.group(1)
    assert 'gradient' not in value
    assert 'rgba(255, 255, 255' in value


def test_base_page_supports_soft_navigation():
    """无刷新切页依赖的容器与脚本必须存在。"""
    root = Path(__file__).resolve().parents[2]
    html = (root / 'static/templates/base.html').read_text(encoding='utf-8')
    for token in (
        'id="page-content"',
        'id="page-styles"',
        'id="page-modals"',
        'id="page-extra-scripts"',
        'js/core/soft-nav.js',
        'js/core/page-lifecycle.js',
        'data-page-global="1"',
        'id="site-loader"',
    ):
        assert token in html


def test_progress_bars_are_flat():
    """进度条只允许纯色填充，不允许渐变与发光。"""
    root = Path(__file__).resolve().parents[2]
    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    match = re.search(r'\.progress-fill \{(.*?)\}', css, re.S)
    assert match, '未找到 .progress-fill 样式'
    block = match.group(1)
    assert 'gradient' not in block
    assert 'box-shadow' not in block
    assert '.progress-fill::before { content: none; }' in css


def test_soft_nav_reloads_page_components():
    """页面组件（search.js 等）必须在每次软导航后重新执行，否则新 DOM 没有事件绑定。"""
    root = Path(__file__).resolve().parents[2]
    js = (root / 'static/js/core/soft-nav.js').read_text(encoding='utf-8')
    assert 'GLOBAL_ASSET' in js and 'isGlobalAsset' in js
    assert 'loadPageComponents' in js
    # 旧实现会按 src 判断「已加载就跳过」，这会让页面组件二次进入时失效
    assert 'script[src="' not in js
    # #page-scripts 是常驻容器，内联脚本也必须显式重跑
    assert "box.querySelectorAll('script')" in js


def test_captcha_modal_does_not_cache_dom():
    """验证码弹窗不能缓存 DOM 引用，否则切页后「发送验证码」会点了没反应。"""
    root = Path(__file__).resolve().parents[2]
    js = (root / 'static/js/core/base.js').read_text(encoding='utf-8')
    start = js.index('var CaptchaModal')
    block = js[start:js.index('window.__showCaptchaModal')]
    # 不得在模块作用域缓存 #captcha-modal 及其子元素
    assert "var modal = document.getElementById('captcha-modal')" not in block
    assert "var captchaImg = document.getElementById('modal-captcha-img')" not in block
    # 每次调用都重新查询
    assert 'function el(id)' in block
    assert block.count('el(') > 10
    # 必须在 show 时按需绑定（切页后 #page-captcha 是新节点）
    assert 'function bind()' in block
    assert "dataset.captchaBound" in block


def test_site_loader_waits_for_real_resources_without_progress_bar():
    """加载页要真实等待资源与字体，带背景，且不再显示进度条。"""
    root = Path(__file__).resolve().parents[2]
    js = (root / 'static/js/core/soft-nav.js').read_text(encoding='utf-8')
    assert 'document.fonts.ready' in js
    assert "addEventListener('load'" in js

    html = (root / 'static/templates/base.html').read_text(encoding='utf-8')
    loader = re.search(r'id="site-loader".*?</div>\s*</div>', html, re.S)
    assert loader, '未找到加载页骨架'
    assert 'site-loader-bg' in loader.group(0)
    assert 'site-loader-bar' not in html

    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    assert '.site-loader-bar' not in css
    assert 'loaderBar' not in css


def test_site_loader_assets_load_first():
    """加载页样式必须内联在 head 最前，且背景 / 图标要最先预加载。"""
    root = Path(__file__).resolve().parents[2]
    html = (root / 'static/templates/base.html').read_text(encoding='utf-8')
    head = html.split('</head>', 1)[0]

    style_at = head.find('id="site-loader-style"')
    assert style_at != -1, '加载页样式未内联'
    # 必须早于任何外部样式表 / 脚本，保证首屏零依赖
    for marker in ('rel="stylesheet"', '<script'):
        pos = head.find(marker)
        assert pos == -1 or style_at < pos, '加载页样式应早于 ' + marker

    assert 'rel="preload" as="image"' in head
    assert 'serve_site_background' in head

    # 样式已迁到内联后，base.css 不再重复定义加载页
    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    assert '.site-loader-panel' not in css
    assert '.site-loader {' not in css


def test_site_loader_reveal_avoids_flash():
    """收起前要先显示页面内容并等背景就绪，避免收起瞬间闪白。"""
    root = Path(__file__).resolve().parents[2]
    html = (root / 'static/templates/base.html').read_text(encoding='utf-8')
    assert 'page-ready' in html
    assert 'bg-loaded' in html
    assert 'slideOut' in html
    # 加载页底色在收起时必须淡出为透明，否则会硬切到页面造成闪烁
    assert 'background-color:rgba(248,250,252,0)' in html


def test_custom_select_dropdown_is_portaled():
    """下拉框挂载到 body，避免被卡片 / 弹窗裁剪。"""
    root = Path(__file__).resolve().parents[2]
    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    js = (root / 'static/js/core/base.js').read_text(encoding='utf-8')
    assert '.custom-select-dropdown.is-portaled' in css
    assert 'document.body.appendChild(dropdown)' in js


def test_nav_dropdown_has_hover_bridge():
    """导航项下方要有透明悬停桥，鼠标经过间隙时下拉不收起。"""
    root = Path(__file__).resolve().parents[2]
    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    assert re.search(r'\.desktop-nav-item::after\s*\{[^}]*top:\s*100%', css, re.S)
    assert re.search(r'\.desktop-nav-dropdown::before\s*\{[^}]*top:\s*-12px', css, re.S)


def test_server_status_bars_are_single_hue():
    """服务器状态进度条只允许单色 / 单色渐变，不允许绿→蓝这类多色渐变。"""
    root = Path(__file__).resolve().parents[2]
    html = (root / 'static/templates/site/server_status.html').read_text(encoding='utf-8')

    def hue(hex_color):
        r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return colorsys.rgb_to_hsv(r, g, b)[0] * 360

    for bar in ('cpu-bar', 'mem-bar'):
        match = re.search(r'id="%s"[^>]*background:\s*([^;"]+)' % bar, html)
        assert match, '未找到 %s 的填充色' % bar
        stops = re.findall(r'#[0-9a-fA-F]{6}', match.group(1))
        assert stops, '%s 未使用明确的色标' % bar
        hues = [hue(s) for s in stops]
        span = max(hues) - min(hues)
        span = min(span, 360 - span)
        assert span < 30, '%s 仍是多色渐变（色相跨度 %.0f°）' % (bar, span)


def test_settings_page_uses_shared_layout():
    with app_module.app.test_request_context('/admin/settings'):
        html = render_template('admin/settings.html')
    assert '系统设置' in html
    assert 'settings-container' in html
    assert 'settings-search' in html
    assert 'category-nav' in html
    # 统一骨架只输出一次页头，不再由页面自己重复 page-container
    assert html.count('返回管理中心') == 1


def test_bot_apply_page_renders():
    with app_module.app.test_request_context('/bots/apply'):
        html = render_template(
            'bots/apply.html',
            user={'id': 1, 'username': 'alice', 'is_admin': False},
            my_applications=[],
            pending_used=0,
            pending_limit=2,
            online_players=['kute_bot'],
        )
    assert '申请假人' in html
    assert 'player-modal' in html
    assert 'kute_bot' in html


def test_admin_bots_page_uses_shared_layout():
    with app_module.app.test_request_context('/admin/bots'):
        html = render_template('admin/bots.html')
    assert '假人申请管理' in html
    assert html.count('返回管理中心') == 1


def test_mod_intros_page_uses_shared_layout():
    with app_module.app.test_request_context('/admin/mod-intros'):
        html = render_template('admin/mod_intros.html', mod_intros=[])
    assert '模组介绍管理' in html
    assert 'mod-intro-add-form' in html
    assert '返回管理中心' in html
    assert 'data-intro-card="' not in html
