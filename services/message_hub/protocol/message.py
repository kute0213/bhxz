"""消息体构建与归一（协议 v2）。

规范
----
    {
      "version": 2,
      "type": "text",                     # text | markdown | card
      "text": "正文",
      "buttons": [                        # 可为空数组
        {
          "id": "approve",
          "label": "同意",
          "style": "primary",             # primary | secondary | danger
          "reply": {                      # ① 优先：回复内容 / 平台指令
            "command": "/bhxz review 42 approve",
            "action": {"type": "review", "payload": {...}}
          },
          "url": "https://site/admin/messages"   # ② 回退：链接
        }
      ],
      "meta": {"is_admin": false, "category": "pending_guide", "item_id": 42}
    }

读取端必须走 :func:`normalize`：v1（按钮 ``action=url``、业务字段在顶层）
会自动升级为 v2，任何历史 payload 都不会解析失败。
"""

import json

from .button import normalize_button
from .constants import DEFAULT_MESSAGE_TYPE, MESSAGE_TYPES, VERSION

_RESERVED_KEYS = ('version', 'type', 'text', 'markdown', 'buttons', 'meta')


def build_message(text, buttons=None, meta=None, msg_type='text', markdown=''):
    """构建一条合法的 v2 消息体。

    ``markdown`` 是给支持 Markdown 的平台准备的排版版本（``text`` 保持纯文本），
    发送端按平台能力二选一；字段为空时不下发，旧发送端会直接忽略。
    """
    if msg_type not in MESSAGE_TYPES:
        msg_type = DEFAULT_MESSAGE_TYPE
    clean_buttons = []
    for button in buttons or []:
        if not isinstance(button, dict):
            continue
        label = str(button.get('label') or '').strip()
        if not label:
            continue
        clean_buttons.append(normalize_button(button, label))
    message = {
        'version': VERSION,
        'type': msg_type,
        'text': str(text or ''),
        'buttons': clean_buttons,
        'meta': dict(meta or {}),
    }
    markdown = str(markdown or '').strip()
    if markdown:
        message['markdown'] = markdown
    return message


def normalize(raw, fallback_text=''):
    """把任意来源（v2 / v1 / JSON 文本 / 空）归一成 v2 消息体。"""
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
        meta = {k: v for k, v in data.items() if k not in _RESERVED_KEYS}

    return build_message(
        data.get('text') or fallback_text,
        buttons=data.get('buttons'),
        meta=meta,
        msg_type=data.get('type'),
        markdown=data.get('markdown'),
    )


def dumps(message):
    """序列化为可存入 ``payload`` 字段的 JSON 文本。"""
    return json.dumps(message, ensure_ascii=False)


def loads(payload, fallback_text=''):
    """把 ``payload`` 文本解析成 v2 消息体（``normalize`` 的语义化别名）。"""
    return normalize(payload, fallback_text)
