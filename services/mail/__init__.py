"""邮件服务包。

包含：
- delivery      SMTP 纯投递实现（失败抛异常，供发送队列与重试任务共用）
- service       SMTP 邮件发送服务（异步队列，失败自动写入重试队列）
- retry         失败邮件重试队列（落库 + 定时任务每 60 秒重发，最多 10 次）
- verification  邮箱验证码生成、存储、验证
- templates     Jinja2 邮件 HTML 模板渲染
"""

from .service import email_service
from .retry import retry_scheduler
from .verification import email_code_service, normalize_email, EmailCodeService
from .templates import (
    broadcast_message,
    buildings_review_result,
    guide_review_pending,
    guide_review_result,
    music_review_result,
    background_review_result,
    review_pending,
    verification_code,
)


def notify_admins(subject: str, body: str, html: str) -> None:
    """向所有配置了邮箱的管理员发送通知邮件（异步、失败静默）。

    待审核提醒等场景统一走此函数，避免各处重复查询管理员列表。
    """
    if not email_service.is_enabled():
        return
    try:
        from core.db import transaction
        with transaction() as conn:
            admins = conn.execute(
                "SELECT email FROM users WHERE is_admin = 1 "
                "AND email IS NOT NULL AND email != ''"
            ).fetchall()
    except Exception:
        return
    for admin in admins:
        email_service.send(admin['email'], subject, body, html)


# 待审核分类 → 邮件独立开关（与群消息开关互不影响）
PENDING_EMAIL_SWITCHES = {
    'pending_guide': 'EMAIL_NOTIFY_GUIDE',
    'pending_music': 'EMAIL_NOTIFY_MUSIC',
    'pending_building': 'EMAIL_NOTIFY_BUILDING',
    'pending_bot': 'EMAIL_NOTIFY_BOT',
    'pending_game_account': 'EMAIL_NOTIFY_GAME_ACCOUNT',
}


def notify_admins_pending(category: str, subject: str, body: str, html: str) -> None:
    """待审核内容的邮件通知统一入口（受总开关 + 分类开关控制）。

    与群消息通道完全独立：邮件关闭不会影响群消息，反之亦然。
    """
    from config import get_config_value
    if not get_config_value('EMAIL_NOTIFY_PENDING', True):
        return
    switch = PENDING_EMAIL_SWITCHES.get(category)
    if switch and not get_config_value(switch, True):
        return
    notify_admins(subject, body, html)
