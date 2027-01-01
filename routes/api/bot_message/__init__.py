"""Bot 消息通道 API —— 群机器人与官网之间的唯一边界。

路由：``/api/bot/messages``（Token 认证，不走表单 CSRF）

  GET  机器人拉取待发送消息（官网 → 群），取走后立即标记为已发送
       查询参数：limit（1-100，默认 20）
       返回：{"success": true, "count": n, "messages": [{id, channel, category, title, content, payload, created_at}]}

  POST 机器人上报收到的群消息（群 → 官网，当前仅落库展示，为后续指令交互预留）
       请求体：{"content": "...", "sender": "...", "group_id": "...", "category": "notice", "title": ""}
       返回：{"success": true, "id": 消息ID}

认证方式（二选一）：
  - ``Authorization: Bearer <Token>``
  - ``X-Bot-Token: <Token>``

Token 与开关都在「系统设置 → 消息中心」或「消息中心」页面维护。
"""

from flask import Blueprint, jsonify, request

from services.message_hub import (
    is_enabled,
    pull_pending,
    record_incoming,
    stats,
    verify_token,
)

bot_message_bp = Blueprint('bot_message', __name__, url_prefix='/api/bot')


def _extract_token():
    """从请求头读取 Token（HTTP 头大小写不敏感）。"""
    auth = (request.headers.get('Authorization') or '').strip()
    if auth.lower().startswith('bearer '):
        return auth[7:].strip()
    return (request.headers.get('X-Bot-Token') or '').strip()


def _error(message, status):
    return jsonify({'success': False, 'message': message}), status


@bot_message_bp.route('/messages', methods=['GET', 'POST'])
def bot_messages():
    """群机器人的统一消息入口（拉取待发送 / 上报已接收）。"""
    if not is_enabled():
        return _error('消息通道未启用：请在管理后台「消息中心」开启并配置 Token', 503)

    if not verify_token(_extract_token()):
        return _error('认证失败：Token 无效', 401)

    if request.method == 'GET':
        try:
            limit = int(request.args.get('limit', 20))
        except (TypeError, ValueError):
            limit = 20
        messages = pull_pending(limit)
        return jsonify({
            'success': True,
            'count': len(messages),
            'messages': messages,
            'stats': stats(),
        })

    data = request.get_json(silent=True) or {}
    content = (data.get('content') or data.get('text') or '').strip()
    if not content:
        return _error('content 不能为空', 400)

    message_id = record_incoming(
        content,
        sender=(data.get('sender') or data.get('user_id') or '')[:128],
        channel=(data.get('channel') or 'group')[:32],
        category=(data.get('category') or 'notice')[:32],
        title=(data.get('title') or '')[:200],
        payload=(data.get('payload') or ''),
    )
    if not message_id:
        return _error('消息落库失败', 500)
    return jsonify({'success': True, 'id': message_id})
