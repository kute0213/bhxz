"""统一消息协议 v2（官网 ↔ 群机器人）。

设计原则
--------
1. **只传一种 JSON 结构**，官网与发送端都不再拼散装字段。
2. **按钮双套**：每个按钮同时携带「回复内容（指令）」与「链接」，
   由发送端自行决定用哪套——优先 ``reply``，平台不支持时回退 ``url``。
3. **管理员身份由发送端判定**：官网不再查库判断，而是信任发送端回传的
   ``is_admin``（Token 即信任边界），据此决定是否执行动作。

消息体
------
    {
      "version": 2,
      "type": "text",                     # text | markdown | card
      "text": "正文",
      "buttons": [
        {
          "id": "approve",
          "label": "同意",
          "style": "primary",              # primary | secondary | danger
          "reply": {                       # ① 优先：发送端转成平台指令
            "command": "/bhxz review 42 approve",
            "action": {                    # 结构化动作，原样回传官网
              "type": "review",
              "payload": {"category": "pending_guide", "item_id": 42, "decision": "approve"}
            }
          },
          "url": "https://site/admin/messages"   # ② 回退：直接发链接
        }
      ],
      "meta": {
        "is_admin": false,
        "category": "pending_guide",
        "item_id": 42,
        "system": true
      }
    }

兼容
----
``normalize()`` 会把 v1（按钮只有 action=url、meta 混在顶层）自动升级为 v2，
任何历史 payload 都能解析成合法结构。
"""

import json

VERSION = 2

_VALID_TYPES = ('text', 'markdown', 'card')
_VALID_STYLES = ('primary', 'secondary', 'danger')
_VALID_ACTIONS = ('url', 'command')


def build_button(label, command='', action=None, url='', style='secondary',
                 button_id=None):
    """构建一个双套按钮：reply（指令）+ url（链接）。"""
    label = str(label or '').strip()
    if not label:
        return None
    style = style if style in _VALID_STYLES else 'secondary'
    button = {
        'id': str(button_id or label),
        'label': label,
        'style': style,
        'reply': None,
        'url': str(url or ''),
    }
    if command or isinstance(action, dict):
        button['reply'] = {
            'command': str(command or ''),
            'action': dict(action) if isinstance(action, dict) else {},
        }
    return button


def build_message(text, buttons=None, meta=None, msg_type='text'):
    """构建一条符合 v2 规范的 JSON 消息体。"""
    if msg_type not in _VALID_TYPES:
        msg_type = 'text'
    clean_buttons = []
    for button in buttons or []:
        if not isinstance(button, dict):
            continue
        label = str(button.get('label') or '').strip()
        if not label:
            continue
        clean_buttons.append(_normalize_button(button, label))
    return {
        'version': VERSION,
        'type': msg_type,
        'text': str(text or ''),
        'buttons': clean_buttons,
        'meta': dict(meta or {}),
    }


def _normalize_button(button, label):
    """把任意来源的按钮归一成 v2 结构（兼容 v1 的 action=url 写法）。"""
    style = button.get('style') if button.get('style') in _VALID_STYLES else 'secondary'
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None

    # v1 兼容：{action: 'url', url, value} 或 {action:'command', value}
    if reply is None and button.get('action') in _VALID_ACTIONS:
        legacy_action = button.get('action')
        if legacy_action == 'url':
            return {
                'id': str(button.get('id') or label),
                'label': label,
                'style': style,
                'reply': None,
                'url': str(button.get('url') or button.get('value') or ''),
            }
        reply = {
            'command': str(button.get('value') or ''),
            'action': {},
        }

    if reply is not None:
        action = reply.get('action') if isinstance(reply.get('action'), dict) else {}
        reply = {'command': str(reply.get('command') or ''), 'action': action}

    return {
        'id': str(button.get('id') or label),
        'label': label,
        'style': style,
        'reply': reply,
        'url': str(button.get('url') or ''),
    }


def dumps(message):
    """序列化为可存入 payload 字段的 JSON 文本。"""
    return json.dumps(message, ensure_ascii=False)


def normalize(raw, fallback_text=''):
    """把任意来源（v1 / v2 / dict / 空）归一成 v2 消息体。"""
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw) if raw.strip() else None
        except (TypeError, ValueError):
            data = None
    if not isinstance(data, dict):
        return build_message(fallback_text, meta={'system': True})

    meta = data.get('meta')
    if not isinstance(meta, dict):
        # v1：业务字段散落在顶层，直接并入 meta
        meta = {k: v for k, v in data.items()
                if k not in ('version', 'type', 'text', 'buttons')}

    return build_message(
        data.get('text') or fallback_text,
        buttons=data.get('buttons'),
        meta=meta,
        msg_type=data.get('type'),
    )
