"""待审核内容的 Bot 群消息通知。

业务侧只需要调用 ``notify_pending(category, title, author)``：
内部的开关判断、文案拼装、入队都在这里完成，调用方不需要关心配置细节。

当前已接入的场景：指南、大喇叭音频、公共建筑、背景图片。
后续新增审核类型时，在 ``CATEGORY_LABELS`` 里补一行即可。
"""

import json

from core.system.logger import log_module

from .store import enqueue

# 分类 → 中文名称（同时用于群消息标题与后台展示）
CATEGORY_LABELS = {
    'pending_guide': '服务器指南',
    'pending_music': '大喇叭音频',
    'pending_building': '公共建筑',
    'pending_background': '背景图片',
}


def _enabled():
    """待审核推送是否开启（总开关 + 该场景开关）。"""
    try:
        from config import get_config_value
        return bool(get_config_value('BOT_MESSAGE_ENABLED', False)) and \
            bool(get_config_value('BOT_NOTIFY_PENDING', True))
    except Exception:
        return False


def notify_pending(category, title, author, action='提交', extra=None):
    """推送一条「新的待审核内容」群消息。

    Args:
        category: CATEGORY_LABELS 中的键，如 'pending_guide'
        title:    内容标题
        author:   提交者用户名
        action:   动作描述（提交 / 申请公开 / 更新），用于文案
        extra:    可选的附加字段（会序列化进 payload，供机器人扩展使用）

    任何异常都在内部吞掉，绝不能因为通知失败影响主业务流程。
    """
    if not _enabled():
        return 0

    label = CATEGORY_LABELS.get(category, '内容')
    title = (title or '').strip() or '（无标题）'
    author = (author or '').strip() or '未知用户'
    content = (
        f'【待审核 · {label}】\n'
        f'{author} {action}了「{title}」\n'
        f'请前往管理后台审核。'
    )
    payload = {'category': category, 'title': title, 'author': author, 'action': action}
    if extra:
        payload.update(extra)
    try:
        return enqueue(
            content,
            title=f'[待审核] {label}',
            category=category,
            payload=json.dumps(payload, ensure_ascii=False),
        )
    except Exception as e:
        log_module('message_hub', 'ERROR', 'Notify', f'待审核群消息推送失败: {e}')
        return 0
