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

认证：``Authorization: Bearer <Token>`` 或 ``X-Bot-Token``。

管理员身份由**发送端**判定（Token 即信任边界），官网不再查库；这样群管理
名单、平台角色等判断逻辑集中在机器人侧，官网只负责执行。
"""

from flask import Blueprint, jsonify, request

from services.message_hub import (
    build_message,
    execute_action,
    is_enabled,
    normalize_message,
    pull_pending,
    record_incoming,
    stats,
    verify_token,
)
from services.message_hub.spec import dumps

bot_message_bp = Blueprint('bot_message', __name__, url_prefix='/api/bot')

# 长轮询上限（秒）：避免长期占用 Waitress 工作线程
MAX_WAIT_SECONDS = 25


def _extract_token():
    """从请求头读取 Token（HTTP 头大小写不敏感）。"""
    auth = (request.headers.get('Authorization') or '').strip()
    if auth.lower().startswith('bearer '):
        return auth[7:].strip()
    return (request.headers.get('X-Bot-Token') or '').strip()


def _error(message, status):
    return jsonify({'success': False, 'message': message}), status


def _as_bool(value):
    if isinstance(value, bool):
        return value
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'y', 'on')


def _collect(limit, wait_seconds):
    """取待发送消息；wait_seconds > 0 时做长轮询，有新消息立即返回。"""
    import time

    if wait_seconds <= 0:
        return pull_pending(limit)

    deadline = time.monotonic() + min(wait_seconds, MAX_WAIT_SECONDS)
    while True:
        messages = pull_pending(limit)
        if messages:
            return messages
        if time.monotonic() >= deadline:
            return []
        # 仅在“队列为空”时短暂让出 CPU，消息一产生就会立刻返回
        time.sleep(0.4)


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
            wait_seconds = float(request.args.get('wait', 0) or 0)
        except (TypeError, ValueError):
            wait_seconds = 0
        messages = _collect(limit, wait_seconds)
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

    data = request.get_json(silent=True) or {}
    content = (data.get('content') or data.get('text') or '').strip()
    action = data.get('action') if isinstance(data.get('action'), dict) else None

    if not content and not action:
        return _error('content 不能为空', 400)

    # 管理员身份由发送端判定，官网直接信任
    is_admin = _as_bool(data.get('is_admin'))
    sender = (data.get('sender') or data.get('sender_id') or '')[:128]
    sender_id = str(data.get('sender_id') or '')[:128]
    username = str(data.get('username') or '')[:64]
    group_id = str(data.get('group_id') or '')[:64]
    meta = {
        'is_admin': is_admin,
        'sender': sender,
        'sender_id': sender_id,
        'username': username,
        'group_id': group_id,
        'system': False,
    }

    # 落库一条入站消息（便于后台溯源，也记录动作结果）
    record_incoming(
        content or f'[动作] {action.get("type") if action else ""}',
        sender=sender,
        channel=(data.get('channel') or 'group')[:32],
        category=(data.get('category') or ('action' if action else 'notice'))[:32],
        title=(data.get('title') or '')[:200],
        payload=dumps(build_message(content, meta=meta)),
    )

    reply_text = ''
    action_ok = None
    if action:
        if not is_admin:
            reply_text = '仅管理员可以执行该操作'
            action_ok = False
        else:
            action_ok, reply_text = execute_action(action, operator=sender or username)
        meta['action_ok'] = action_ok

    reply = build_message(reply_text, meta=meta)
    return jsonify({
        'success': True,
        'message': reply,
        # 兼容字段，推荐使用 message.meta
        'is_admin': is_admin,
        'action_ok': action_ok,
    })
