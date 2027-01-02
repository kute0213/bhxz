"""平台原生按钮：把协议 v2 的按钮转成 AstrBot 的可移植按钮组件。

AstrBot 4.30+ 提供 ``Button`` / ``ActionRow``：

* **支持按钮的平台**（QQ 官方机器人、KOOK、钉钉、企业微信、Telegram、
  Discord、Slack、Lark 等）会渲染成原生按钮，点击即触发回调；
* **不支持按钮的平台**（如 OneBot v11 / 部分 QQ 群适配器）由 AstrBot 自动
  降级为 ``fallback_text`` 文本，因此这里把「回复内容（指令）」写进
  ``fallback_text``，用户仍可复制指令完成操作；
* 组件不可用（旧版 AstrBot）时返回空列表，调用方回退为纯文本消息。

按钮优先级与协议一致：**回复内容优先，链接回退**。
"""

try:  # AstrBot 4.30+
    from astrbot.api.message_components import ActionRow, Button
except Exception:  # pragma: no cover - 旧版本或单测环境
    ActionRow = None
    Button = None

# 每行最多按钮数（QQ 内联键盘限制，上界由 AstrBot 校验）
MAX_BUTTONS_PER_ROW = 5

_STYLE_MAP = {
    'primary': 'PRIMARY',
    'danger': 'DANGER',
    'secondary': 'DEFAULT',
}


def _button_mode(button):
    """按钮落地方式：``('reply', reply)`` / ``('url', 链接)`` / ``('none', None)``。

    与协议层保持一致（优先回复内容、回退链接），这里内联实现是为了让本模块
    能在没有包上下文的场景（单测直接加载文件）里独立工作。
    """
    reply = button.get('reply') if isinstance(button.get('reply'), dict) else None
    if reply and (reply.get('command') or reply.get('action')):
        return 'reply', reply
    url = str(button.get('url') or '')
    if url:
        return 'url', url
    if reply:
        return 'reply', reply
    return 'none', None


def available():
    """当前 AstrBot 是否提供可移植按钮组件。"""
    return Button is not None and ActionRow is not None


# 已知能渲染 Markdown 的平台标识（AstrBot 平台名，小写）
MARKDOWN_PLATFORMS = {
    'telegram', 'discord', 'slack', 'lark', 'dingtalk', 'wecom',
    'kook', 'qq_official_webhook', 'satori',
}


def supports_markdown(platform_name):
    """平台是否适合发送 Markdown 文案（未知平台一律按纯文本处理）。"""
    return str(platform_name or '').strip().lower() in MARKDOWN_PLATFORMS


def _style(button):
    """把协议里的 style 映射成 AstrBot 的 Button.Style。"""
    name = _STYLE_MAP.get(str(button.get('style') or 'secondary'), 'DEFAULT')
    try:
        return getattr(Button.Style, name)
    except Exception:
        return Button.Style.DEFAULT


def _button_id(button, index, used):
    """生成非空且唯一的按钮 ID（平台要求）。"""
    base = str(button.get('id') or button.get('label') or f'btn{index}').strip() or f'btn{index}'
    candidate = base
    suffix = 1
    while candidate in used:
        suffix += 1
        candidate = f'{base}-{suffix}'
    used.add(candidate)
    return candidate


def build_action_rows(message):
    """把消息体里的按钮转成 ``ActionRow`` 列表（不可用时返回空列表）。

    每个按钮都带上「回复内容」与「链接」中的可用部分，并把指令写进
    ``fallback_text``，保证不支持按钮的平台依然能完成任务。
    """
    if not available():
        return []

    used_ids = set()
    buttons = []
    fallbacks = []
    for index, button in enumerate(message.get('buttons') or []):
        if not isinstance(button, dict):
            continue
        label = str(button.get('label') or '').strip()
        if not label:
            continue
        mode, payload = _button_mode(button)
        if mode == 'none':
            continue
        button_id = _button_id(button, index, used_ids)

        if mode == 'reply':
            command = str((payload or {}).get('command') or '').strip()
            action = (payload or {}).get('action') or {}
            if not command and not action:
                continue
            try:
                callback = Button.CallbackAction(data={
                    'id': button_id,
                    'label': label,
                    'command': command,
                    'action': action,
                })
                buttons.append(Button(id=button_id, label=label,
                                      action=callback, style=_style(button)))
            except Exception:
                continue
            fallbacks.append(f'{label}：{command}' if command else label)
        else:  # url
            try:
                buttons.append(Button(id=button_id, label=label,
                                      action=Button.UrlAction(url=str(payload)),
                                      style=_style(button)))
            except Exception:
                continue
            fallbacks.append(f'{label}：{payload}')

    if not buttons:
        return []

    rows = []
    for start in range(0, len(buttons), MAX_BUTTONS_PER_ROW):
        chunk = buttons[start:start + MAX_BUTTONS_PER_ROW]
        rows.append(ActionRow(buttons=chunk, fallback_text='\n'.join(fallbacks)))
    return rows


def build_message_chain(message, supports_command=True, native_buttons=True,
                        fmt='text'):
    """把一条协议消息转成可直接发送的 ``MessageChain``。

    Args:
        message: 归一后的 v2 消息体（``protocol.normalize`` 的返回值）
        supports_command: 平台是否接受文本指令（决定纯文本渲染方式）
        native_buttons: 是否尝试使用平台原生按钮
        fmt: 文案格式，``markdown`` 用 Markdown 版本，其余用纯文本

    Returns:
        (chain, has_native_buttons)
    """
    try:
        from astrbot.api.event import MessageChain
        from astrbot.api.message_components import Plain
    except Exception:  # pragma: no cover - 不同小版本导出位置差异
        from astrbot.api.message_components import MessageChain, Plain  # type: ignore

    try:
        from .protocol import render
    except ImportError:
        from protocol import render

    rows = build_action_rows(message) if native_buttons else []
    if rows:
        # 按钮已承载操作，正文只发文本，避免指令重复刷屏
        text = (str(message.get('markdown') or '').strip() if fmt == 'markdown'
                else str(message.get('text') or '').strip())
        if fmt == 'markdown' and not text:
            text = str(message.get('text') or '').strip()
    else:
        text = render(message, fmt=fmt, supports_command=supports_command)
    chain = MessageChain([Plain(text)] + list(rows)) if rows else MessageChain([Plain(text)])
    return chain, bool(rows)
