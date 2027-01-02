"""待审核内容的 Bot 群消息通知。

业务侧只需要调用 ``notify_pending(category, title, author)``：
内部的开关判断、文案拼装、入队都在这里完成，调用方不需要关心配置细节。

扩展新分类
----------
::

    from services.message_hub import register_category
    register_category('pending_mod', '模组介绍', switch='BOT_NOTIFY_MOD')

再在 ``services.mail`` 里补邮件开关、在 ``review.py`` 补审核地址即可。
"""

from core.system.logger import log_module

from .protocol import build_button
from .transport import push

# 分类 → 中文名称（同时用于群消息标题与后台展示）
CATEGORY_LABELS = {
    'pending_guide': '服务器指南',
    'pending_music': '大喇叭音频',
    'pending_building': '公共建筑',
    'pending_background': '背景图片',
    'pending_bot': '假人申请',
    'pending_game_account': '游戏账号申请',
}

# 分类 → 该类型的独立开关（关闭后只有这一类不推送）
CATEGORY_SWITCHES = {
    'pending_guide': 'BOT_NOTIFY_GUIDE',
    'pending_music': 'BOT_NOTIFY_MUSIC',
    'pending_building': 'BOT_NOTIFY_BUILDING',
    'pending_background': 'BOT_NOTIFY_BACKGROUND',
    'pending_bot': 'BOT_NOTIFY_BOT',
    'pending_game_account': 'BOT_NOTIFY_GAME_ACCOUNT',
}


def register_category(category, label, switch=None):
    """注册一个待审核分类（幂等，供业务模块扩展）。"""
    category = str(category or '').strip()
    if not category:
        raise ValueError('分类标识不能为空')
    CATEGORY_LABELS[category] = str(label or category)
    if switch:
        CATEGORY_SWITCHES[category] = str(switch)
    return category


def _flag(key, default=True):
    try:
        from config import get_config_value
        return bool(get_config_value(key, default))
    except Exception:
        return default


def bot_enabled_for(category):
    """某个分类是否需要推送群消息（通道开关 + 总开关 + 分类开关）。"""
    if not _flag('BOT_MESSAGE_ENABLED', False):
        return False
    if not _flag('BOT_NOTIFY_PENDING', True):
        return False
    switch = CATEGORY_SWITCHES.get(category)
    if switch and not _flag(switch, True):
        return False
    return True


def build_review_buttons(category, item_id):
    """构造「同意 / 驳回」按钮（reply 指令优先，url 链接回退）。"""
    if not item_id:
        return []
    buttons = []
    for decision, label_text, style in (
        ('approve', '同意', 'primary'),
        ('reject', '驳回', 'danger'),
    ):
        buttons.append(build_button(
            label_text,
            command=f'/bhxz review {category} {item_id} {decision}',
            action={
                'type': 'review',
                'payload': {
                    'category': category,
                    'item_id': int(item_id),
                    'decision': decision,
                },
            },
            url=f'{_site_url()}/admin/messages',
            style=style,
            button_id=decision,
        ))
    return buttons


def notify_pending(category, title, author, action='提交', extra=None, item_id=None):
    """推送一条「新的待审核内容」群消息。

    Args:
        category: CATEGORY_LABELS 中的键，如 'pending_guide'
        title:    内容标题
        author:   提交者用户名
        action:   动作描述（提交 / 申请公开 / 更新），用于文案
        extra:    可选的附加字段（会序列化进 payload，供机器人扩展使用）
        item_id:  对应业务记录的 ID；写入 payload 后，后台可直接「一键同意 / 驳回」

    任何异常都在内部吞掉，绝不能因为通知失败影响主业务流程。
    """
    if not bot_enabled_for(category):
        return 0

    label = CATEGORY_LABELS.get(category, '内容')
    title = (title or '').strip() or '（无标题）'
    author = (author or '').strip() or '未知用户'
    site = _site_url()
    content = (
        f'【待审核 · {label}】\n'
        f'{author} {action}了「{title}」\n'
        f'请前往管理后台审核：{site}/admin/messages'
    )
    # 同一内容的 Markdown 排版版本：支持 Markdown 的平台优先使用
    markdown = (
        f'**【待审核 · {label}】**\n'
        f'{author} {action}了「{title}」\n'
        f'请前往 [管理后台]({site}/admin/messages) 审核。'
    )
    payload = {
        'category': category, 'title': title, 'author': author, 'action': action,
        'system': True, 'is_admin': False,
    }
    if item_id:
        payload['item_id'] = item_id
    if extra:
        payload.update(extra)

    try:
        return push(
            content,
            title=f'[待审核] {label}',
            category=category,
            meta=payload,
            buttons=build_review_buttons(category, item_id),
            markdown=markdown,
        )
    except Exception as e:
        log_module('message_hub', 'ERROR', 'Notify', f'待审核群消息推送失败: {e}')
        return 0


def _site_url():
    """官网根地址（用于消息按钮中的链接）。"""
    try:
        from config import get_config_value
        return str(get_config_value('BOT_SITE_URL', 'http://127.0.0.1:5000') or '').rstrip('/')
    except Exception:
        return 'http://127.0.0.1:5000'
