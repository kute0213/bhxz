"""协议层：消息体与按钮的构建 / 归一，纯数据、无 Flask 与数据库依赖。

官网与发送端（AstrBot 插件）都按这一层的结构对话：

* :mod:`message` —— 消息体（``build_message`` / ``normalize`` / ``dumps``）；
* :mod:`button`  —— 按钮（``build_button`` / ``normalize_button`` / ``button_mode``）；
* :mod:`constants` —— 版本号与枚举。
"""

from .button import build_button, button_mode, normalize_button
from .constants import (
    ACTION_REVIEW,
    BUTTON_MODES,
    BUTTON_STYLES,
    DEFAULT_BUTTON_STYLE,
    DEFAULT_MESSAGE_TYPE,
    MESSAGE_TYPES,
    VERSION,
)
from .message import build_message, dumps, loads, normalize

__all__ = [
    'VERSION', 'MESSAGE_TYPES', 'BUTTON_STYLES', 'BUTTON_MODES',
    'DEFAULT_BUTTON_STYLE', 'DEFAULT_MESSAGE_TYPE', 'ACTION_REVIEW',
    'build_button', 'normalize_button', 'button_mode',
    'build_message', 'normalize', 'dumps', 'loads',
]
