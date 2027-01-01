"""入站消息（群 → 官网）：请求解析与回复构造。

职责边界
--------
* **解析**：把发送端 POST 上来的 JSON 归一成 :class:`InboundMessage`，
  负责布尔值容错、长度裁剪与缺省值，路由层不再处理这些细节；
* **回复**：按协议 v2 构造回复消息体，把管理员判定结果、动作执行结果
  原样回显到 ``meta``，发送端据此决定是否在群里回话。

管理员身份由**发送端**判定（平台权限 / 名单），官网只校验 Token 并信任
请求体中的 ``is_admin``，因此这里不做任何账号查询。
"""

from dataclasses import dataclass, field

from ..protocol import build_message

_TRUE_VALUES = ('1', 'true', 'yes', 'y', 'on')


def as_bool(value):
    """把各种写法（bool / 'true' / 1 / 'on'）统一成布尔值。"""
    if isinstance(value, bool):
        return value
    return str(value or '').strip().lower() in _TRUE_VALUES


def _text(value, limit):
    return str(value or '').strip()[:limit]


@dataclass
class InboundMessage:
    """一条已归一化的入站消息。"""

    content: str = ''
    sender: str = ''
    sender_id: str = ''
    username: str = ''
    group_id: str = ''
    channel: str = 'group'
    category: str = 'notice'
    title: str = ''
    is_admin: bool = False
    action: dict | None = None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def is_empty(self):
        """既没有正文也没有动作时，请求非法。"""
        return not self.content and not self.action

    @property
    def storage_text(self):
        """落库展示用文本（纯动作用 ``[动作] xxx`` 占位）。"""
        if self.content:
            return self.content
        action_type = (self.action or {}).get('type') or ''
        return f'[动作] {action_type}'

    def meta(self, action_ok=None):
        """回复消息的 ``meta``：原样回显发送端判定结果。"""
        meta = {
            'is_admin': self.is_admin,
            'sender': self.sender,
            'sender_id': self.sender_id,
            'username': self.username,
            'group_id': self.group_id,
            'system': False,
        }
        if action_ok is not None:
            meta['action_ok'] = action_ok
        return meta

    def reply(self, text, action_ok=None):
        """构造回复消息体（协议 v2）。"""
        return build_message(text, meta=self.meta(action_ok))


def parse_inbound(payload):
    """把请求体解析成 :class:`InboundMessage`（字段类型与长度都做兜底）。"""
    data = payload if isinstance(payload, dict) else {}
    action = data.get('action') if isinstance(data.get('action'), dict) else None
    content = str(data.get('content') or data.get('text') or '').strip()
    return InboundMessage(
        content=content,
        sender=_text(data.get('sender'), 128) or _text(data.get('sender_id'), 128),
        sender_id=_text(data.get('sender_id'), 128),
        username=_text(data.get('username'), 64),
        group_id=_text(data.get('group_id'), 64),
        channel=_text(data.get('channel'), 32) or 'group',
        category=_text(data.get('category'), 32) or ('action' if action else 'notice'),
        title=_text(data.get('title'), 200),
        is_admin=as_bool(data.get('is_admin')),
        action=action,
        raw=data,
    )
