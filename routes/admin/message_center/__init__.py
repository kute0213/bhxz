"""消息中心管理页面 —— 邮件 / Bot 群消息收发统一管理。

页面：/admin/messages
接口：
  GET    /admin/api/messages            列表 + 概览（支持 direction / limit / offset）
  POST   /admin/api/messages/test      发一条测试群消息
  POST   /admin/api/messages/clear     清空消息（可选 direction）
  DELETE /admin/api/messages/<id>      删除单条消息
  POST   /admin/api/messages/token     生成新 Token

配置项本身（开关 / Token / 官网地址 / 群号 / 队列上限）复用系统设置的注册表
（config.py 的 SETTINGS_REGISTRY 中「消息中心」分类），本页面通过
/admin/api/settings 与 /admin/api/settings/save 读写，避免重复实现一套保存逻辑。
"""

from flask import jsonify, request

from core.auth import admin_required
from core.helpers import render_page
from routes.admin import admin_bp
from services.message_hub import (
    clear_messages,
    delete_message,
    enqueue,
    generate_token,
    get_token,
    is_enabled,
    list_messages,
    site_base_url,
    stats,
)


@admin_bp.route('/admin/messages')
@admin_required
def admin_message_center_page():
    """消息中心页面（配置项服务端渲染，列表由 AJAX 加载）。"""
    from config import SETTINGS_REGISTRY, get_config_value

    config_items = []
    for key, default, stype, label, description, category in SETTINGS_REGISTRY:
        if category != '消息中心':
            continue
        config_items.append({
            'key': key,
            'label': label,
            'description': description,
            'type': stype,
            'default': default,
            # 密码类（Token）不回填真实值，页面上“留空不修改”，避免泄露到 HTML
            'value': '' if stype == 'password' else get_config_value(key, default),
        })
    return render_page('admin/message_center.html', config_items=config_items)


@admin_bp.route('/admin/api/messages')
@admin_required
def admin_api_messages():
    """消息列表 + 通道概览。"""
    direction = (request.args.get('direction') or '').strip() or None
    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    try:
        offset = int(request.args.get('offset', 0))
    except (TypeError, ValueError):
        offset = 0

    messages = list_messages(direction=direction, limit=limit, offset=offset)
    return jsonify({
        'success': True,
        'messages': messages,
        'stats': stats(),
        'channel': {
            'enabled': is_enabled(),
            'has_token': bool(get_token()),
            'site_url': site_base_url(),
            'endpoint': '/api/bot/messages',
        },
    })


@admin_bp.route('/admin/api/messages/test', methods=['POST'])
@admin_required
def admin_api_messages_test():
    """入队一条测试消息，用于验证 AstrBot 插件链路是否打通。"""
    message_id = enqueue(
        '这是一条来自滨海小镇官网的测试消息，收到即表示消息通道已打通。',
        title='[测试] 消息通道连通性',
        category='test',
    )
    if not message_id:
        return jsonify({'success': False, 'message': '测试消息写入失败'}), 500
    if not is_enabled():
        return jsonify({
            'success': True,
            'id': message_id,
            'message': '已入队，但消息通道未启用（需开启开关并配置 Token）',
        })
    return jsonify({'success': True, 'id': message_id, 'message': '测试消息已入队'})


@admin_bp.route('/admin/api/messages/clear', methods=['POST'])
@admin_required
def admin_api_messages_clear():
    """清空消息（direction=out / in，留空清空全部）。"""
    data = request.get_json(silent=True) or {}
    direction = (data.get('direction') or '').strip() or None
    deleted = clear_messages(direction)
    return jsonify({'success': True, 'deleted': deleted})


@admin_bp.route('/admin/api/messages/<int:message_id>', methods=['DELETE'])
@admin_required
def admin_api_message_delete(message_id):
    """删除单条消息。"""
    if not delete_message(message_id):
        return jsonify({'success': False, 'message': '消息不存在'}), 404
    return jsonify({'success': True})


@admin_bp.route('/admin/api/messages/token', methods=['POST'])
@admin_required
def admin_api_messages_token():
    """生成并保存新的 64 位 Token（旧 Token 立即失效）。"""
    token = generate_token()
    return jsonify({'success': True, 'token': token})
