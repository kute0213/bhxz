"""消息中心 —— 官网与群机器人之间的消息通道。

对外能力：
  - enqueue / pull_pending / record_incoming / list_messages / delete_message / clear_messages
  - notify_pending(category, title, author)：待审核内容推送（业务侧唯一入口）
  - verify_token(token) / is_enabled() / site_base_url()：供 /api/bot/messages 鉴权使用

设计原则：
  - 官网只负责「入队 / 出队」，不直接连接 IM 平台；真正的发送由 AstrBot 插件完成
  - 所有配置来自 config.py 的 SETTINGS_REGISTRY（管理后台可改、热生效）
  - Token 使用 hmac.compare_digest 常量时间比较，避免时序攻击
"""

import hmac
import secrets

from config import get_config_value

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
from .actions import execute as execute_action, execute_review
from .notify import CATEGORY_LABELS, notify_pending
from .review import REVIEW_ACTIONS, review_target
from .spec import (
    build_button,
    build_message,
    dumps as dumps_message,
    normalize as normalize_message,
)

__all__ = [
    'DIR_IN', 'DIR_OUT', 'STATUS_PENDING', 'STATUS_SENT', 'STATUS_RECEIVED',
    'STATUS_FAILED', 'CATEGORY_LABELS',
    'enqueue', 'pull_pending', 'record_incoming', 'list_messages',
    'count_messages', 'delete_message', 'clear_messages', 'stats',
    'mark_resolved', 'cleanup_expired', 'notify_pending', 'verify_token', 'is_enabled',
    'site_base_url', 'get_token', 'generate_token',
    'REVIEW_ACTIONS', 'review_target',
    'build_button', 'build_message', 'dumps_message', 'normalize_message',
    'execute_action', 'execute_review',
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
