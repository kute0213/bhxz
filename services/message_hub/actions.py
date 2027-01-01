"""机器人回传动作的执行层。

发送端（AstrBot 插件）判断完「回复者是否为管理员」后，把按钮的
``reply.action`` 原样回传；官网在这里决定是否执行、执行什么。

目前支持的动作：

    {"type": "review", "payload": {"category": "pending_guide",
                                   "item_id": 42, "decision": "approve"}}

执行方式：复用既有业务审核视图（内部调用视图函数，不再发真实 HTTP 请求），
这样 RCON 生成假人、白名单开通、通知作者等副作用全部保持一致。
"""

from flask import session

from core.system.logger import log_module

from .review import REVIEW_ACTIONS

_DECISIONS = ('approve', 'reject')


def _resolve_admin_id():
    """取一个管理员账号作为内部执行身份（审核视图需要管理员会话）。"""
    try:
        from core.db import get_db
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT id FROM users WHERE is_admin = 1 ORDER BY id ASC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        return row['id'] if row else None
    except Exception:
        return None


def _match_endpoint(path):
    """按 URL 反查视图函数与路径参数。"""
    from app import app as flask_app
    adapter = flask_app.url_map.bind('localhost')
    endpoint, args = adapter.match(path, method='POST')
    return flask_app, flask_app.view_functions[endpoint], args


def _call_view(admin_id, path, body):
    """以管理员身份在进程内调用业务视图，返回 (success, payload)。"""
    flask_app, view, args = _match_endpoint(path)
    headers = {'X-Requested-With': 'XMLHttpRequest'}
    with flask_app.test_request_context(path, method='POST', json=body, headers=headers):
        session['user_id'] = admin_id
        result = view(**args)

    status = 200
    data = result
    if isinstance(result, tuple):
        data = result[0]
        if len(result) > 1 and isinstance(result[1], int):
            status = result[1]
    payload = {}
    if hasattr(data, 'get_json'):
        payload = data.get_json(silent=True) or {}
    elif isinstance(data, dict):
        payload = data
    success = bool(payload.get('success', status < 400))
    return success, payload


def execute_review(category, item_id, decision, operator=''):
    """执行一次审核动作，返回 (success, message_text)。"""
    if decision not in _DECISIONS:
        return False, '未知的审核动作'
    action = REVIEW_ACTIONS.get(category)
    if not action:
        return False, '该类型暂不支持在群内审核'
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return False, '内容编号无效'

    admin_id = _resolve_admin_id()
    if not admin_id:
        return False, '官网没有可用的管理员账号'

    path = action[decision].format(id=item_id)
    body = {'action': decision} if action.get('action_body') else {}
    try:
        success, payload = _call_view(admin_id, path, body)
    except Exception as e:
        log_module('message_hub', 'ERROR', 'Actions',
                   f'执行审核动作失败 {category}#{item_id}: {e}')
        return False, '审核执行失败，请到后台处理'

    label = '同意' if decision == 'approve' else '驳回'
    log_module('message_hub', 'INFO', 'Actions',
               f'{operator or "-"} 群内{label} {category}#{item_id}：'
               f'{"成功" if success else "失败"}')
    if success:
        return True, f'{label}成功（{category} #{item_id}）'
    return False, str(payload.get('message') or payload.get('error') or '审核失败')


def execute(action, operator=''):
    """执行发送端回传的动作，返回 (success, message_text)。"""
    if not isinstance(action, dict):
        return False, '动作格式错误'
    action_type = action.get('type')
    payload = action.get('payload') if isinstance(action.get('payload'), dict) else {}

    if action_type == 'review':
        return execute_review(
            str(payload.get('category') or ''),
            payload.get('item_id'),
            str(payload.get('decision') or ''),
            operator=operator,
        )
    return False, f'不支持的动作类型：{action_type or "空"}'
