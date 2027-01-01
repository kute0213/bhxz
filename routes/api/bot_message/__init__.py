"""Bot 消息通道 API —— 官网与群机器人之间的唯一边界（协议 v2）。

路由：``/api/bot/messages``（Token 认证，不走表单 CSRF）

  GET  机器人拉取待发送消息（官网 → 群），取走后立即标记为已发送
       ?limit=20&wait=0（wait 为长轮询秒数，0-25，有新消息立即返回）
       返回：{"success", "count", "messages": [{id, message: {...v2...}, ...}], "stats"}

  POST 机器人上报群消息，或回传按钮动作（群 → 官网）
       {
         "content": "原始文本",
         "sender": "昵称", "sender_id": "平台用户ID", "group_id": "群号",
         "is_admin": true,           <-- 由发送端判断，官网信任该值
         "action": {                 <-- 可选：按钮动作
            "type": "review",
            "payload": {"category": "pending_guide", "item_id": 42, "decision": "approve"}
         }
       }
       返回：统一 JSON 消息体（执行结果文本 + meta）

本路由只做「鉴权 → 解析 → 分发 → 回复」四步，具体流程都在
``services.message_hub`` 的 transport / actions 层实现。
"""

from flask import Blueprint, jsonify, request

from services.message_hub import (
    MAX_WAIT_SECONDS,
    collect,
    execute_action,
    is_enabled,
    normalize_message,
    parse_inbound,
    record_incoming,
    stats,
    verify_token,
)
from services.message_hub.protocol import dumps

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
    """群机器人的统一消息入口（拉取待发送 / 上报接收 / 执行动作）。"""
    if not is_enabled():
        return _error('消息通道未启用：请在管理后台「消息中心」开启并配置 Token', 503)

    if not verify_token(_extract_token()):
        return _error('认证失败：Token 无效', 401)

    if request.method == 'GET':
        try:
            limit = int(request.args.get('limit', 20))
        except (TypeError, ValueError):
            limit = 20
        try:
            wait_seconds = min(float(request.args.get('wait', 0) or 0), MAX_WAIT_SECONDS)
        except (TypeError, ValueError):
            wait_seconds = 0
        messages = collect(limit, wait_seconds)
        # 每条消息统一转成 v2 JSON：{version, type, text, buttons, meta}
        for message in messages:
            message['message'] = normalize_message(
                message.get('payload'), message.get('content'))
        return jsonify({
            'success': True,
            'count': len(messages),
            'messages': messages,
            'stats': stats(),
        })

    inbound = parse_inbound(request.get_json(silent=True) or {})
    if inbound.is_empty:
        return _error('content 不能为空', 400)

    # 落库一条入站消息（便于后台溯源，也记录动作结果）
    record_incoming(
        inbound.storage_text,
        sender=inbound.sender,
        channel=inbound.channel,
        category=inbound.category,
        title=inbound.title,
        payload=dumps(inbound.reply('')),
    )

    action_ok = None
    reply_text = ''
    if inbound.action:
        if not inbound.is_admin:
            # 管理员判定权在发送端：非管理员一律不执行
            action_ok, reply_text = False, '仅管理员可以执行该操作'
        else:
            action_ok, reply_text = execute_action(
                inbound.action, operator=inbound.sender or inbound.username)

    return jsonify({
        'success': True,
        'message': inbound.reply(reply_text, action_ok=action_ok),
        # 兼容字段，推荐使用 message.meta
        'is_admin': inbound.is_admin,
        'action_ok': action_ok,
    })
