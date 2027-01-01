"""消息中心 —— 官网与群机器人之间的消息通道（协议 v2）。

分层
----
::

    protocol/   协议层：消息体 / 按钮的构建与归一（纯数据，无框架依赖）
    transport/  传输层：入站解析（群 → 官网）、出站入队与长轮询（官网 → 群）
    actions/    动作层：发送端回传动作的注册表与执行（进程内复用业务视图）
    store.py    存储层：独立 DuckDB 队列
    notify.py   业务入口：待审核内容推送
    review.py   审核地址模板（后台与动作层共享）

对外只暴露本文件中的名字；业务代码禁止直接读写 ``store``。
"""

import hmac
import secrets

from config import get_config_value

from .actions import dispatch as execute_action
from .actions import execute_review, register as register_action
from .notify import CATEGORY_LABELS, notify_pending, register_category
from .protocol import (
    VERSION as PROTOCOL_VERSION,
    build_button,
    button_mode,
    dumps as dumps_message,
    normalize as normalize_message,
)
from .review import REVIEW_ACTIONS, review_target
from .store import (
    DIR_IN,
    DIR_OUT,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RECEIVED,
    STATUS_SENT,
    clear_messages,
    cleanup_expired,
    count_messages,
    delete_message,
    enqueue,
    list_messages,
    mark_resolved,
    pull_pending,
    record_incoming,
    stats,
)
from .transport import (
    MAX_WAIT_SECONDS,
    InboundMessage,
    collect,
    parse_inbound,
    push,
)

__all__ = [
    # 协议
    'PROTOCOL_VERSION', 'build_button', 'button_mode', 'normalize_message',
    'dumps_message',
    # 传输
    'InboundMessage', 'parse_inbound', 'push', 'collect', 'MAX_WAIT_SECONDS',
    # 存储
    'DIR_IN', 'DIR_OUT', 'STATUS_PENDING', 'STATUS_SENT', 'STATUS_RECEIVED',
    'STATUS_FAILED', 'enqueue', 'pull_pending', 'record_incoming',
    'list_messages', 'count_messages', 'delete_message', 'clear_messages',
    'stats', 'mark_resolved', 'cleanup_expired',
    # 通知与审核
    'CATEGORY_LABELS', 'notify_pending', 'register_category',
    'REVIEW_ACTIONS', 'review_target',
    # 动作
    'execute_action', 'execute_review', 'register_action',
    # 鉴权
    'verify_token', 'is_enabled', 'get_token', 'generate_token',
    'site_base_url',
]


def get_token():
    """读取当前认证 Token（未配置返回空串）。"""
    return str(get_config_value('BOT_MESSAGE_TOKEN', '') or '').strip()


def is_enabled():
    """消息通道是否可用：总开关开启且已配置 Token。"""
    return bool(get_config_value('BOT_MESSAGE_ENABLED', False)) and bool(get_token())


def verify_token(token):
    """常量时间校验 Token；未配置 Token 时一律拒绝。"""
    expected = get_token()
    if not expected or not token:
        return False
    return hmac.compare_digest(str(expected), str(token))


def generate_token():
    """生成并保存一个新的 64 位十六进制 Token，返回该 Token。"""
    token = secrets.token_hex(32)
    from services.settings_manager import set_setting
    set_setting('BOT_MESSAGE_TOKEN', token)
    return token


def site_base_url():
    """官网根地址（去掉末尾斜杠），供后台展示 / 插件配置参考。"""
    return str(get_config_value('BOT_SITE_URL', 'http://127.0.0.1:5000') or '').rstrip('/')
