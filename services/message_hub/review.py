"""待审核消息 → 审核动作地址映射。

消息中心展示「一键同意 / 驳回」按钮时，前端不需要知道各业务的 URL 规则：
后端按 category 返回 approve_url / reject_url，前端直接 POST 即可。

新增审核类型时只需要在这里补一条：

    'pending_xxx': {
        'approve': '/admin/xxx/{id}/approve',
        'reject': '/admin/xxx/{id}/reject',
    }

对于只用一个端点、靠请求体区分动作的业务（如大喇叭音频），
把 approve / reject 指向同一地址并设置 ``action_body=True``。
"""

REVIEW_ACTIONS = {
    'pending_guide': {
        'approve': '/admin/guides/{id}/approve',
        'reject': '/admin/guides/{id}/reject',
    },
    'pending_building': {
        'approve': '/admin/buildings/{id}/approve',
        'reject': '/admin/buildings/{id}/reject',
    },
    'pending_music': {
        'approve': '/admin/music/{id}/review',
        'reject': '/admin/music/{id}/review',
        'action_body': True,
    },
    'pending_background': {
        'approve': '/admin/backgrounds/{id}/approve',
        'reject': '/admin/backgrounds/{id}/reject',
    },
    'pending_bot': {
        'approve': '/admin/api/bots/{id}/approve',
        'reject': '/admin/api/bots/{id}/reject',
    },
    'pending_game_account': {
        'approve': '/admin/api/game-accounts/applications/{id}/approve',
        'reject': '/admin/api/game-accounts/applications/{id}/reject',
    },
}


def review_target(category, item_id):
    """返回某条待审核消息的审核地址，无法审核时返回 None。"""
    action = REVIEW_ACTIONS.get(category)
    if not action or not item_id:
        return None
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return None
    return {
        'item_id': item_id,
        'approve_url': action['approve'].format(id=item_id),
        'reject_url': action['reject'].format(id=item_id),
        'action_body': bool(action.get('action_body')),
    }
