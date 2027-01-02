"""出站消息（官网 → 群）：入队、拉取与长轮询。

所有「官网主动发消息」的入口都收敛到 :func:`push`，业务侧只需要给分类与
正文，协议序列化、队列上限、长轮询细节都在这一层完成。
"""

import time

from ..protocol import build_message, dumps
from ..store import enqueue, pull_pending

# 长轮询上限（秒）：避免长期占用 Waitress 工作线程
MAX_WAIT_SECONDS = 25
# 队列为空时的让步间隔，消息一产生就会立刻返回
_POLL_INTERVAL = 0.4


def push(content, title='', category='notice', channel='group', meta=None,
         buttons=None, markdown=''):
    """把一条消息序列化成 v2 并写入待发送队列，返回消息 ID（失败为 0）。

    ``content`` 是纯文本正文，``markdown`` 是同一内容的 Markdown 排版版本，
    由发送端按平台能力二选一。
    """
    message = build_message(content, buttons=buttons, meta=meta, markdown=markdown)
    return enqueue(
        message['text'],
        title=title,
        category=category,
        channel=channel,
        payload=dumps(message),
    )


def collect(limit=20, wait_seconds=0):
    """拉取待发送消息；``wait_seconds > 0`` 时做长轮询，有新消息立即返回。"""
    if wait_seconds <= 0:
        return pull_pending(limit)

    deadline = time.monotonic() + min(wait_seconds, MAX_WAIT_SECONDS)
    while True:
        messages = pull_pending(limit)
        if messages:
            return messages
        if time.monotonic() >= deadline:
            return []
        time.sleep(_POLL_INTERVAL)
