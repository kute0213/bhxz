"""AstrBot 4.30.x 插件：滨海小镇官网消息桥。

功能
  1. 拉取：定时 GET  <官网>/api/bot/messages，把官网产生的待发送消息推送到指定群；
  2. 上报：可选把群消息 POST 回 <官网>/api/bot/messages（预留，默认关闭）；
  3. 认证：请求头 Authorization: Bearer <Token>，Token 在官网后台「消息中心」生成。

配置项见 _conf_schema.json，全部可在 AstrBot 面板中修改。

依赖：aiohttp（AstrBot 自带）。
"""

import asyncio
import json
import time

import aiohttp

from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register

try:  # 不同小版本 MessageChain 的导出位置略有差异，做兼容导入
    from astrbot.api.message_components import MessageChain, Plain
except Exception:  # pragma: no cover - 兼容旧版
    from astrbot.api.event import MessageChain  # type: ignore
    from astrbot.api.message_components import Plain  # type: ignore


PLUGIN_NAME = 'astrbot_plugin_bhxz_bridge'


def _build_base_url(config):
    """把 site_url + site_port 归一成 http://host:port 形式（去掉末尾斜杠）。"""
    site = str(config.get('site_url') or '').strip()
    port = config.get('site_port') or 5000
    if not site:
        site = '127.0.0.1'
    if not site.startswith('http://') and not site.startswith('https://'):
        site = 'http://' + site
    # 已经有端口（或 https 默认 443）时不再追加
    host_part = site.split('://', 1)[1]
    has_port = (':' in host_part) and (host_part.rsplit(':', 1)[-1].isdigit())
    if not has_port:
        site = f'{site}:{int(port)}'
    return site.rstrip('/')


def _build_session(config):
    """拼装 unified_msg_origin：优先用完整 target_session，否则用 平台:群:群号。"""
    target = str(config.get('target_session') or '').strip()
    if target:
        return target
    group = str(config.get('group_id') or '').strip()
    if not group:
        return ''
    platform = str(config.get('platform') or 'aiocqhttp').strip() or 'aiocqhttp'
    if platform == 'aiocqhttp':
        return f'aiocqhttp:GroupMessage:{group}'
    return f'{platform}:GroupMessage:{group}'


@register(
    PLUGIN_NAME,
    'kute0213',
    '滨海小镇官网消息桥：拉取官网待发消息推送到群，并可上报群消息',
    '1.0.0',
)
class BhxzBridge(Star):
    """官网 ↔ 群 的消息桥。"""

    def __init__(self, context: Context, config: dict = None):
        super().__init__(context)
        self.config = config or {}
        self._task = None
        self._session = None
        self._sent_guard = {}
        # 官网回复的管理员判定缓存：umo -> bool，供指令鉴权使用
        self._admin_cache = {}

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    async def initialize(self):
        if not self.config.get('enable', True):
            logger.info(f'[{PLUGIN_NAME}] 插件已禁用，不启动轮询')
            return
        if not str(self.config.get('token') or '').strip():
            logger.warning(f'[{PLUGIN_NAME}] 未配置认证 Token，轮询不会启动')
            return
        if not _build_session(self.config):
            logger.warning(f'[{PLUGIN_NAME}] 未配置群号 / 会话标识，轮询不会启动')
            return

        self._session = aiohttp.ClientSession()
        self._task = asyncio.create_task(self._poll_loop())
        logger.info(
            f'[{PLUGIN_NAME}] 已启动，官网 {_build_base_url(self.config)}，'
            f'目标会话 {_build_session(self.config)}'
        )

    async def terminate(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        logger.info(f'[{PLUGIN_NAME}] 已停止')

    # ------------------------------------------------------------------
    # 轮询拉取
    # ------------------------------------------------------------------
    def _headers(self):
        return {
            'Authorization': f'Bearer {str(self.config.get("token") or "").strip()}',
            'Accept': 'application/json',
        }

    async def _poll_loop(self):
        while True:
            try:
                await self._poll_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # 任何异常都不允许中断轮询
                logger.warning(f'[{PLUGIN_NAME}] 拉取消息失败: {exc}')
                await asyncio.sleep(3)
                continue
            # 长轮询已经“有新消息立即返回”，这里只需极小间隔衔接下一轮，
            # 不再人为等满一个轮询周期，消息几乎是实时送达的。
            await asyncio.sleep(1)

    async def _poll_once(self):
        base = _build_base_url(self.config)
        interval = max(3, int(self.config.get('poll_interval') or 10))
        wait = max(0, min(interval - 1, 25))
        url = f'{base}/api/bot/messages?limit=20&wait={wait}'
        timeout = aiohttp.ClientTimeout(total=wait + 15)
        async with self._session.get(url, headers=self._headers(), timeout=timeout) as resp:
            if resp.status == 401:
                logger.error(f'[{PLUGIN_NAME}] 认证失败，请检查 Token')
                return
            if resp.status == 503:
                logger.warning(f'[{PLUGIN_NAME}] 官网消息通道未启用')
                return
            if resp.status != 200:
                logger.warning(f'[{PLUGIN_NAME}] 拉取失败，HTTP {resp.status}')
                return
            data = await resp.json(content_type=None)

        messages = (data or {}).get('messages') or []
        if not messages:
            return

        session = _build_session(self.config)
        for item in messages:
            # 官网统一返回 JSON 消息体：{version, type, text, buttons, meta}
            body = item.get('message') or {}
            text = (body.get('text') or item.get('content') or '').strip()
            buttons = body.get('buttons') or []
            meta = body.get('meta') or {}
            if not text and not buttons:
                continue

            lines = [text] if text else []
            for button in buttons:
                label = button.get('label') or ''
                if button.get('action') == 'command':
                    lines.append(f'[{label}] {button.get("value") or ""}'.strip())
                else:
                    lines.append(f'[{label}] {button.get("url") or ""}'.strip())
            plain = '\n'.join(line for line in lines if line)

            try:
                await self.context.send_message(session, MessageChain([Plain(plain)]))
                logger.info(
                    f'[{PLUGIN_NAME}] 已推送消息 {item.get("id")}'
                    f'（分类 {meta.get("category") or "notice"}）'
                )
            except Exception as exc:
                logger.error(f'[{PLUGIN_NAME}] 推送消息 {item.get("id")} 失败: {exc}')

    # ------------------------------------------------------------------
    # 群消息上报（预留）
    # ------------------------------------------------------------------
    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        if not self.config.get('upload_group_messages', False):
            return
        try:
            text = (event.message_str or '').strip()
            if not text:
                return
            ignore = [p for p in str(self.config.get('upload_ignore_prefix') or '').split(',') if p]
            if any(text.startswith(p) for p in ignore):
                return

            # 简单去重：同一内容 3 秒内只上报一次，避免多适配器重复事件
            key = f'{event.unified_msg_origin}|{text}'
            now = time.time()
            if now - self._sent_guard.get(key, 0) < 3:
                return
            self._sent_guard[key] = now
            if len(self._sent_guard) > 500:
                self._sent_guard.clear()

            base = _build_base_url(self.config)
            payload = {
                'content': text,
                'sender': str(getattr(event, 'get_sender_name', lambda: '')() or ''),
                'group_id': str(self.config.get('group_id') or ''),
                'category': 'notice',
                'payload': json.dumps({'umo': event.unified_msg_origin}, ensure_ascii=False),
            }
            async with self._session.post(
                f'{base}/api/bot/messages', json=payload,
                headers=self._headers(), timeout=15,
            ) as resp:
                if resp.status not in (200, 201):
                    logger.warning(f'[{PLUGIN_NAME}] 上报群消息失败，HTTP {resp.status}')
                    return
                data = await resp.json(content_type=None)

            # 官网回复统一 JSON：meta.is_admin 决定是否执行该用户的指令
            reply = (data or {}).get('message') or {}
            meta = reply.get('meta') or {}
            is_admin = bool(meta.get('is_admin'))
            self._admin_cache[event.unified_msg_origin] = is_admin
            logger.info(
                f'[{PLUGIN_NAME}] 上报成功，用户 {meta.get("username") or "-"} '
                f'is_admin={is_admin}'
            )
            if reply.get('text'):
                return reply['text']
        except Exception as exc:
            logger.warning(f'[{PLUGIN_NAME}] 上报群消息异常: {exc}')

    def is_admin(self, unified_msg_origin):
        """最近一次上报后，官网判定该会话用户是否为管理员。"""
        return bool(self._admin_cache.get(unified_msg_origin))

    # ------------------------------------------------------------------
    # 指令：手动查看通道状态
    # ------------------------------------------------------------------
    @filter.command('bhxz')
    async def bhxz_status(self, event: AstrMessageEvent):
        """查看消息桥状态：/bhxz"""
        base = _build_base_url(self.config)
        session = _build_session(self.config) or '（未配置）'
        yield event.plain_result(
            f'滨海小镇消息桥\n官网：{base}\n目标会话：{session}\n'
            f'长轮询：{max(3, int(self.config.get("poll_interval") or 10))} 秒（有新消息立即返回）\n'
            f'上报群消息：{"开启" if self.config.get("upload_group_messages") else "关闭"}'
        )
