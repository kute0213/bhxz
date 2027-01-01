"""进程内调用业务视图：让群内动作与后台操作共用同一套业务逻辑。

不做真实 HTTP：用 ``test_request_context`` 构造一个临时请求，把管理员
会话注入后直接调用视图函数，因此 RCON、白名单、作者通知等副作用全部
保持一致，不需要为群聊另写一套审核实现。

注意：**禁止 ``from app import app``**。以 ``python app.py`` 启动时入口模块
是 ``__main__``，``sys.modules`` 里没有 ``app``，这句会把整个 ``app.py``
重新导入一遍（第二个 Flask 实例 + 第二套后台任务，DuckDB 还会因文件锁
冲突抛错），群内审核就会报「审核执行失败」。
"""

from flask import g, has_app_context, session


def resolve_admin_id():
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


def running_app():
    """取当前运行中的 Flask 应用实例（绝不触发二次导入）。"""
    from flask import Flask, current_app

    if has_app_context():
        return current_app._get_current_object()

    import sys
    for name in ('__main__', 'app'):
        module = sys.modules.get(name)
        candidate = getattr(module, 'app', None) if module else None
        if isinstance(candidate, Flask):
            return candidate
    raise RuntimeError('找不到运行中的 Flask 应用实例')


def match_endpoint(path):
    """按 URL 反查视图函数与路径参数。"""
    flask_app = running_app()
    adapter = flask_app.url_map.bind('localhost')
    endpoint, args = adapter.match(path, method='POST')
    return flask_app, flask_app.view_functions[endpoint], args


def call_view(admin_id, path, body):
    """以管理员身份在进程内调用业务视图，返回 ``(success, payload)``。"""
    flask_app, view, args = match_endpoint(path)
    headers = {'X-Requested-With': 'XMLHttpRequest'}
    with flask_app.test_request_context(path, method='POST', json=body, headers=headers):
        session['user_id'] = admin_id
        # 外层请求（/api/bot/messages）与本请求共享同一个 g，先清掉可能被
        # 缓存成 None 的当前用户，避免 admin_required 误判为未登录
        g.pop('_current_user', None)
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
    return bool(payload.get('success', status < 400)), payload
