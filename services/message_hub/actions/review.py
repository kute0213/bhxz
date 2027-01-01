"""``review`` 动作：群内一键同意 / 驳回待审核内容。

发送端回传的 payload 形如::

    {"category": "pending_guide", "item_id": 42, "decision": "approve"}

官网按 ``review.REVIEW_ACTIONS`` 找到对应业务视图，用管理员身份在进程内
调用，因此与后台点按钮完全等价（含 RCON、白名单、作者通知等副作用）。
"""

from core.system.logger import log_module
from ..review import REVIEW_ACTIONS
from .base import register
from .runner import call_view, resolve_admin_id

_DECISIONS = {'approve': '同意', 'reject': '驳回'}


@register('review')
def review_action(payload, operator=''):
    """执行一次审核，返回 ``(success, text)``。"""
    category = str(payload.get('category') or '').strip()
    decision = str(payload.get('decision') or '').strip()
    item_id = payload.get('item_id')

    if decision not in _DECISIONS:
        return False, '未知的审核动作'
    action = REVIEW_ACTIONS.get(category)
    if not action:
        return False, '该类型暂不支持在群内审核'
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return False, '内容编号无效'

    admin_id = resolve_admin_id()
    if not admin_id:
        return False, '官网没有可用的管理员账号'

    path = action[decision].format(id=item_id)
    body = {'action': decision} if action.get('action_body') else {}
    try:
        success, result = call_view(admin_id, path, body)
    except Exception as exc:
        import traceback
        log_module('message_hub', 'ERROR', 'Actions',
                   f'执行审核动作失败 {category}#{item_id}: '
                   f'{type(exc).__name__}: {exc}\n{traceback.format_exc()}')
        return False, f'审核执行失败：{type(exc).__name__}: {exc}'

    label = _DECISIONS[decision]
    log_module('message_hub', 'INFO', 'Actions',
               f'{operator or "-"} 群内{label} {category}#{item_id}：'
               f'{"成功" if success else "失败"}')
    if success:
        return True, f'{label}成功（{category} #{item_id}）'
    return False, str(result.get('message') or result.get('error') or '审核失败')
