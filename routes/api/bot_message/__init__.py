"""Bot 消息通道 API —— 群机器人与官网之间的唯一边界。

路由：``/api/bot/messages``（Token 认证，不走表单 CSRF）

  GET  机器人拉取待发送消息（官网 → 群），取走后立即标记为已发送
       查询参数：limit（1-100，默认 20）、wait（长轮询秒数，0-25，默认 0）
       返回：{"success": true, "count": n, "messages": [{id, channel, category, title, content, payload, created_at}], "stats": {...}}

       wait > 0 时若队列为空会挂起等待，**一旦有新消息立刻返回**，
       避免「消息已经产生但机器人要等下一个轮询周期」的延迟；默认 0 表示立即返回。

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
    build_message,
    dumps_message,
    is_enabled,
    normalize_message,
    pull_pending,
    record_incoming,
    stats,
    verify_token,
)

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
        try:
            wait_seconds = float(request.args.get('wait', 0) or 0)
        except (TypeError, ValueError):
            wait_seconds = 0
        messages = _collect(limit, wait_seconds)
        # 每条消息统一转成规范 JSON：{version, type, text, buttons, meta}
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
    if not content:
        return _error('content 不能为空', 400)

    # 回复的用户是否为官网管理员：发送端据此决定是否执行
    is_admin, user_exists = _lookup_admin(data)

    sender = (data.get('sender') or data.get('user_id') or '')[:128]
    username = str(data.get('username') or '').strip()[:64]
    incoming = build_message(content, meta={
        'is_admin': is_admin,
        'user_exists': user_exists,
        'username': username,
        'group_id': str(data.get('group_id') or '')[:64],
        'sender': sender,
        'system': False,
    })

    message_id = record_incoming(
        content,
        sender=sender,
        channel=(data.get('channel') or 'group')[:32],
        category=(data.get('category') or 'notice')[:32],
        title=(data.get('title') or '')[:200],
        payload=dumps_message(incoming),
    )
    if not message_id:
        return _error('消息落库失败', 500)

    # 回复同样使用统一 JSON 结构；meta 中带 is_admin，发送端解析后决定是否执行
    reply = build_message('', meta={
        'is_admin': is_admin,
        'user_exists': user_exists,
        'username': username,
        'system': False,
    })
    return jsonify({
        'success': True,
        'id': message_id,
        'message': reply,
        # 兼容字段，建议使用 message.meta
        'is_admin': is_admin,
        'user_exists': user_exists,
    })


def _lookup_admin(data):
    """按 username / user_id 查询官网账号，返回 (是否管理员, 账号是否存在)。"""
    username = str(data.get('username') or '').strip()
    user_id = data.get('user_id')
    if not username and not user_id:
        return False, False
    try:
        from core.db import get_db
        conn = get_db()
        try:
            if user_id:
                row = conn.execute(
                    "SELECT is_admin FROM users WHERE id = ?", (user_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT is_admin FROM users WHERE username = ? COLLATE NOCASE",
                    (username,),
                ).fetchone()
        finally:
            conn.close()
    except Exception:
        return False, False
    if not row:
        return False, False
    return bool(row['is_admin']), True
