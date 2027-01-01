"""统一消息体规范（官网 ↔ 群机器人）。

所有消息（含拉取到的通知与上报后的回复）都是同一个 JSON 结构，
发送端只需解析这一种结构，不需要为不同场景写分支：

    {
      "version": 1,
      "type": "text",                 # text | markdown | card
      "text": "纯文本内容",
      "buttons": [                    # 可为空数组
        {
          "id": "approve",
          "label": "前往审核",
          "action": "url",            # url（打开链接）/ command（机器人执行指令）
          "url": "https://...",       # action=url 时使用
          "value": "",                # action=command 时使用
          "style": "primary"          # primary / secondary / danger
        }
      ],
      "meta": {
        "is_admin": false,            # 该消息对应的用户是否为官网管理员
        "user_exists": false,         # 官网是否存在该账号
        "username": "",
        "category": "pending_guide",  # 业务分类（通知类消息）
        "item_id": 123,               # 待审核内容 ID
        "system": true                # 是否系统自动生成
      }
    }

兼容策略：历史消息的 payload 可能是旧格式（或为空），``normalize()`` 会退化为
只用纯文本构造一个合法消息体，保证任何客户端都不会拿到“非 JSON”。
"""

import json

VERSION = 1

_VALID_TYPES = ('text', 'markdown', 'card')
_VALID_ACTIONS = ('url', 'command')


def build_message(text, buttons=None, meta=None, msg_type='text'):
    """构建一条符合规范的 JSON 消息体。"""
    if msg_type not in _VALID_TYPES:
        msg_type = 'text'
    clean_buttons = []
    for button in buttons or []:
        if not isinstance(button, dict):
            continue
        label = str(button.get('label') or '').strip()
        if not label:
            continue
        action = button.get('action') if button.get('action') in _VALID_ACTIONS else 'url'
        clean_buttons.append({
            'id': str(button.get('id') or label),
            'label': label,
            'action': action,
            'url': str(button.get('url') or ''),
            'value': str(button.get('value') or ''),
            'style': str(button.get('style') or 'secondary'),
        })
    return {
        'version': VERSION,
        'type': msg_type,
        'text': str(text or ''),
        'buttons': clean_buttons,
        'meta': dict(meta or {}),
    }


def dumps(message):
    """序列化为可存入 payload 字段的 JSON 文本。"""
    return json.dumps(message, ensure_ascii=False)


def normalize(raw, fallback_text=''):
    """把任意来源（JSON 文本 / dict / 空）归一成合法消息体。"""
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
        # 兼容旧 payload：顶层业务字段直接并入 meta
        meta = {k: v for k, v in data.items()
                if k not in ('version', 'type', 'text', 'buttons')}
    return build_message(
        data.get('text') or fallback_text,
        buttons=data.get('buttons'),
        meta=meta,
        msg_type=data.get('type'),
    )
