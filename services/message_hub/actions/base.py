"""动作注册表：发送端回传的 ``action.type`` → 处理函数。

扩展方式
--------
新增一种群内可执行动作，只需写一个 ``handler(payload, operator) -> (ok, text)``
并在模块内 ``@register('类型')`` 注册，官网侧不需要改动路由或分发逻辑：

    @register('ping')
    def ping(payload, operator=''):
        return True, 'pong'

发送端只要回传 ``{"type": "ping", "payload": {...}}`` 就能触发。
"""

from core.system.logger import log_module

_handlers = {}


def register(action_type):
    """注册动作处理器的装饰器。"""
    action_type = str(action_type or '').strip()
    if not action_type:
        raise ValueError('动作类型不能为空')

    def decorator(func):
        _handlers[action_type] = func
        return func

    return decorator


def get_handler(action_type):
    """取动作处理器，未注册返回 ``None``。"""
    return _handlers.get(str(action_type or '').strip())


def registered_types():
    """已注册的动作类型（按字典序）。"""
    return sorted(_handlers)


def dispatch(action, operator=''):
    """执行一个动作，返回 ``(success, text)``。

    格式错误、类型未知都不抛异常，而是返回可读的失败原因，
    让发送端能直接把这句话发回群里。
    """
    if not isinstance(action, dict):
        return False, '动作格式错误'

    action_type = str(action.get('type') or '').strip()
    handler = get_handler(action_type)
    if handler is None:
        log_module('message_hub', 'WARNING', 'Actions',
                   f'收到未注册的动作类型: {action_type or "空"}')
        return False, f'不支持的动作类型：{action_type or "空"}'

    payload = action.get('payload') if isinstance(action.get('payload'), dict) else {}
    try:
        return handler(payload, operator)
    except Exception as exc:  # 处理器自身的异常不能打断消息通道
        import traceback
        log_module('message_hub', 'ERROR', 'Actions',
                   f'动作 {action_type} 执行异常: {type(exc).__name__}: {exc}\n'
                   f'{traceback.format_exc()}')
        return False, f'动作执行失败：{type(exc).__name__}: {exc}'
