"""按钮模型：一个按钮同时携带「回复内容」与「链接」两套。

发送端按平台能力择优：

* ``reply``：结构化回复内容（``command`` 供人输入 / 平台指令，``action`` 供程序执行）；
* ``url``：平台不支持回复内容时直接发链接。

官网不关心发送端最终用哪套，因此不需要按平台分别适配。
"""

from .constants import (
    BUTTON_STYLES,
    DEFAULT_BUTTON_STYLE,
    LEGACY_BUTTON_ACTIONS,
)


def build_button(label, command='', action=None, url='', style='secondary',
                 button_id=None):
    """构建一个双套按钮；``label`` 为空时返回 ``None``。"""
    label = str(label or '').strip()
    if not label:
        return None
    style = style if style in BUTTON_STYLES else DEFAULT_BUTTON_STYLE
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


def normalize_button(button, label=None):
    """把任意来源（v1 / v2）的按钮归一成 v2 结构。"""
    button = button if isinstance(button, dict) else {}
    label = str(label or button.get('label') or '').strip()
    style = button.get('style') if button.get('style') in BUTTON_STYLES else DEFAULT_BUTTON_STYLE
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None

    # v1 兼容：{action: 'url'|'command', url, value}
    if reply is None and button.get('action') in LEGACY_BUTTON_ACTIONS:
        if button.get('action') == 'url':
            return {
                'id': str(button.get('id') or label),
                'label': label,
                'style': style,
                'reply': None,
                'url': str(button.get('url') or button.get('value') or ''),
            }
        reply = {'command': str(button.get('value') or ''), 'action': {}}

    if reply is not None:
        reply = {
            'command': str(reply.get('command') or ''),
            'action': reply.get('action') if isinstance(reply.get('action'), dict) else {},
        }

    return {
        'id': str(button.get('id') or label),
        'label': label,
        'style': style,
        'reply': reply,
        'url': str(button.get('url') or ''),
    }


def button_mode(button, supports_command=True):
    """决定按钮如何落地：``('reply', reply)`` / ``('url', 链接)`` / ``('none', None)``。

    规则：**优先回复内容，回退链接**；两者都不可用时返回 ``none``，调用方跳过该按钮。
    """
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None
    if supports_command and reply and (reply.get('command') or reply.get('action')):
        return 'reply', reply
    url = str(button.get('url') or '')
    if url:
        return 'url', url
    if reply:  # 平台不支持回复内容且没有链接：至少把回复内容原样发出来
        return 'reply', reply
    return 'none', None
