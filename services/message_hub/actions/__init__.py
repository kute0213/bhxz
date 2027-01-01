"""动作执行层：把发送端回传的 ``action`` 落到具体业务。

分层
----
* :mod:`base`   —— 动作注册表（``register`` / ``dispatch``），新增动作零改动；
* :mod:`runner` —— 进程内调用业务视图（复用后台逻辑与全部副作用）；
* :mod:`review` —— ``review`` 动作（群内一键同意 / 驳回）。

对外入口是 :func:`dispatch`（别名 ``execute_action``）与 :func:`execute_review`。
"""

from .base import dispatch, get_handler, register, registered_types
from .review import review_action
from .runner import (  # noqa: F401  兼容旧调用方 / 单测
    call_view,
    match_endpoint,
    resolve_admin_id,
    running_app,
)

# 兼容旧名字（历史代码与本仓库单测使用 ``_running_app``）
_running_app = running_app
_resolve_admin_id = resolve_admin_id
_match_endpoint = match_endpoint
_call_view = call_view


def execute_review(category, item_id, decision, operator=''):
    """按分类执行审核动作，返回 ``(success, text)``。"""
    return review_action(
        {'category': category, 'item_id': item_id, 'decision': decision},
        operator=operator,
    )


# 对外主入口（``execute_action`` 为业务层沿用的名字）
execute = dispatch

__all__ = [
    'register', 'get_handler', 'registered_types',
    'dispatch', 'execute', 'execute_review',
    'review_action', 'running_app', '_running_app',
    'call_view', 'match_endpoint', 'resolve_admin_id',
]
