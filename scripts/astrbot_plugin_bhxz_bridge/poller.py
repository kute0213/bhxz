"""长轮询任务：拉取官网待发消息并交给平台发送。

发送端对每条消息的处理流程：
    拉取 → protocol.normalize → 交给发送函数（原生按钮 / 文本指令 / 链接）
"""

import asyncio


class MessagePoller:
    """把官网消息持续推送到群的独立任务。"""

    def __init__(self, client, send_func, logger, supports_command=True,
                 native_buttons=True, interval=10, limit=20):
        self.client = client
        self.send_func = send_func              # async (message:dict) -> bool
        self.logger = logger
        self.supports_command = supports_command
        self.native_buttons = native_buttons
        self.interval = max(3, int(interval or 10))
        self.limit = limit
        self._task = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        if not self._task:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _run(self):
        while True:
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.logger.warning(f'[bhxz] 拉取消息失败: {exc}')
                await asyncio.sleep(3)
                continue
            # 长轮询已做到“有新消息立即返回”，这里只需极小间隔衔接下一轮
            await asyncio.sleep(1)

    async def poll_once(self):
        try:
            from .protocol import normalize
        except ImportError:  # 以脚本方式加载时走绝对导入
            from protocol import normalize

        wait = max(0, min(self.interval - 1, 25))
        messages = await self.client.pull(limit=self.limit, wait=wait)
        for item in messages:
            message = normalize(item.get('message'), item.get('content') or '')
            has_body = bool(str(message.get('text') or '').strip() or message.get('buttons'))
            if not has_body:
                continue
            try:
                await self.send_func(message)
                self.logger.info(
                    f"[bhxz] 已推送消息 {item.get('id')}"
                    f"（分类 {message['meta'].get('category') or 'notice'}）"
                )
            except Exception as exc:
                self.logger.error(f"[bhxz] 推送消息 {item.get('id')} 失败: {exc}")

