"""协议层：解析官网下发的 v2 JSON 消息（纯 Python，无框架依赖）。

官网消息体：
    {
      "version": 2,
      "type": "text",
      "text": "正文",
      "buttons": [
        {"id": "approve", "label": "同意", "style": "primary",
         "reply": {"command": "/bhxz review pending_guide 42 approve",
                   "action": {"type": "review", "payload": {...}}},
         "url": "https://site/admin/messages"}
      ],
      "meta": {"is_admin": false, "category": "pending_guide", "item_id": 42}
    }

按钮双套规则：**优先 reply（转成平台指令），不可用时回退 url（发链接）**。
"""

VERSION = 2

_DEFAULT_BUTTON_STYLE = 'secondary'


def normalize(raw, fallback_text=''):
    """把任意来源（v1 / v2 / 空）归一成 v2 结构。"""
    data = raw if isinstance(raw, dict) else None
    if data is None:
        return _empty(fallback_text)

    meta = data.get('meta')
    if not isinstance(meta, dict):
        meta = {k: v for k, v in data.items()
                if k not in ('version', 'type', 'text', 'buttons')}

    buttons = []
    for button in data.get('buttons') or []:
        if not isinstance(button, dict) or not str(button.get('label') or '').strip():
            continue
        buttons.append(_normalize_button(button))

    return {
        'version': VERSION,
        'type': data.get('type') or 'text',
        'text': str(data.get('text') or fallback_text or ''),
        'buttons': buttons,
        'meta': meta,
    }


def _empty(text):
    return {
        'version': VERSION,
        'type': 'text',
        'text': str(text or ''),
        'buttons': [],
        'meta': {},
    }


def _normalize_button(button):
    label = str(button.get('label')).strip()
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None
    if reply is None and button.get('action') in ('url', 'command'):
        # v1 兼容
        if button.get('action') == 'url':
            reply = None
        else:
            reply = {'command': str(button.get('value') or ''), 'action': {}}
    if reply is not None:
        reply = {
            'command': str(reply.get('command') or ''),
            'action': reply.get('action') if isinstance(reply.get('action'), dict) else {},
        }
    return {
        'id': str(button.get('id') or label),
        'label': label,
        'style': button.get('style') or _DEFAULT_BUTTON_STYLE,
        'reply': reply,
        'url': str(button.get('url') or ''),
    }


def button_mode(button, supports_command=True):
    """决定按钮如何落地：('reply', reply) / ('url', 链接) / ('none', None)。"""
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None
    if supports_command and reply and (reply.get('command') or reply.get('action')):
        return 'reply', reply
    url = str(button.get('url') or '')
    if url:
        return 'url', url
    if reply:  # 平台不支持指令且没有链接：至少把命令文本发出来
        return 'reply', reply
    return 'none', None


def render_text(message, supports_command=True):
    """把消息体渲染成可直接发送的纯文本（含按钮降级）。

    纯文本用于不支持 Markdown / 原生按钮的平台（如 OneBot v11 的 QQ 群）。
    """
    lines = []
    text = str(message.get('text') or '').strip()
    if text:
        lines.append(text)
    for button in message.get('buttons') or []:
        mode, payload = button_mode(button, supports_command)
        if mode == 'reply':
            command = str(payload.get('command') or '').strip()
            if command:
                lines.append(f'[{button["label"]}] {command}')
        elif mode == 'url':
            lines.append(f'[{button["label"]}] {payload}')
    return '\n'.join(lines)


def render_markdown(message, supports_command=True):
    """把消息体渲染成 Markdown（标题加粗、按钮用代码块 / 链接）。

    优先使用官网下发的 ``markdown`` 正文；没有时用 ``text`` 兜底。
    按钮：支持指令时用行内代码展示可复制的指令，否则退化为链接。
    """
    lines = []
    body = str(message.get('markdown') or '').strip()
    if not body:
        body = str(message.get('text') or '').strip()
    if body:
        lines.append(body)
    for button in message.get('buttons') or []:
        label = button.get('label') or ''
        mode, payload = button_mode(button, supports_command)
        if mode == 'reply':
            command = str(payload.get('command') or '').strip()
            if command:
                lines.append(f'**{label}**：`{command}`')
        elif mode == 'url':
            lines.append(f'**[{label}]({payload})**')
    return '\n'.join(lines)


def render(message, fmt='text', supports_command=True):
    """按格式渲染：``markdown`` 走 Markdown 版本，其余走纯文本。"""
    if fmt == 'markdown':
        return render_markdown(message, supports_command)
    return render_text(message, supports_command)


def parse_review_command(args):
    """解析 ``review <category> <item_id> <decision>``，返回官网 action 或 None。"""
    if len(args) != 3:
        return None
    category, item_id, decision = args
    if decision not in ('approve', 'reject'):
        return None
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return None
    return {
        'type': 'review',
        'payload': {
            'category': str(category),
            'item_id': item_id,
            'decision': decision,
        },
    }
