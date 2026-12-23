"""管理后台模板回归测试：统一页面骨架与关键交互容器。"""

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


def test_custom_select_dropdown_is_portaled():
    """下拉框挂载到 body，避免被卡片 / 弹窗裁剪。"""
    root = Path(__file__).resolve().parents[2]
    css = (root / 'static/css/base.css').read_text(encoding='utf-8')
    js = (root / 'static/js/core/base.js').read_text(encoding='utf-8')
    assert '.custom-select-dropdown.is-portaled' in css
    assert 'document.body.appendChild(dropdown)' in js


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
    assert 'intro-card' not in html
