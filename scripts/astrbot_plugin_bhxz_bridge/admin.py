"""管理员判定（纯 Python）：身份判断完全在发送端完成。

判定顺序：
  1. 平台事件自带的 ``is_admin`` / ``is_admin()``（如 Telegram 管理员、QQ 群主/管理）；
  2. 配置项 ``admin_ids``（逗号分隔的 QQ 号 / 用户 ID）显式放行；
  3. 其余一律视为普通用户。

官网不做任何身份判断，完全信任这里的结果（Token 即信任边界）。
"""


def _split_ids(raw):
    if not raw:
        return set()
    if isinstance(raw, (list, tuple, set)):
        parts = list(raw)
    else:
        parts = str(raw).replace('，', ',').split(',')
    return {str(p).strip() for p in parts if str(p).strip()}


def sender_id_of(event):
    """尽量从平台事件里取出稳定的用户 ID。"""
    for name in ('get_sender_id', 'get_user_id', 'get_sender_name'):
        func = getattr(event, name, None)
        if callable(func):
            try:
                value = func()
            except Exception:
                continue
            if value:
                return str(value)
    for attr in ('sender_id', 'user_id', 'sender'):
        value = getattr(event, attr, None)
        if value:
            return str(value)
    return ''


class AdminResolver:
    """按平台权限与配置名单判断发言人是否管理员。"""

    def __init__(self, config=None):
        config = config or {}
        self.admin_ids = _split_ids(config.get('admin_ids'))
        self.trust_platform = bool(config.get('trust_platform_admin', True))

    def is_admin(self, event):
        if self.trust_platform:
            flag = getattr(event, 'is_admin', None)
            try:
                value = flag() if callable(flag) else flag
            except Exception:
                value = None
            if isinstance(value, bool):
                return value
        sid = sender_id_of(event)
        return bool(sid and sid in self.admin_ids)
