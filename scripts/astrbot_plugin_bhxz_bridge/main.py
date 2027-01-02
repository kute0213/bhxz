"""滨海小镇官网消息桥 —— AstrBot 4.30.x 插件入口。

模块划分：
    protocol.py  协议解析（v2 JSON、按钮双套、指令解析）
    client.py    官网 HTTP 客户端
    admin.py     管理员判定（平台权限 + 配置名单）
    poller.py    长轮询推送任务
    main.py      入口：装配、指令、群消息上报

职责边界：
  - 官网只负责「生成消息 / 执行动作」，不判断身份；
  - 发送端（本插件）负责「转成平台指令 + 判断回复者是否管理员」，再回传官网。
"""

import asyncio
import time

import aiohttp

from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register

try:
    from .admin import AdminResolver, sender_id_of
    from .client import SiteClient
    from .native import build_message_chain, supports_markdown
    from .poller import MessagePoller
    from .protocol import normalize, parse_review_command, render_text
except ImportError:  # 以脚本方式加载时走绝对导入
    from admin import AdminResolver, sender_id_of
    from client import SiteClient
    from native import build_message_chain, supports_markdown
    from poller import MessagePoller
    from protocol import normalize, parse_review_command, render_text


PLUGIN_NAME = 'astrbot_plugin_bhxz_bridge'


def _build_base_url(config):
    """把 site_url + site_port 归一成 http://host:port。"""
    site = str(config.get('site_url') or '').strip() or '127.0.0.1'
    port = config.get('site_port') or 5000
    if not site.startswith(('http://', 'https://')):
        site = 'http://' + site
    host_part = site.split('://', 1)[1]
    has_port = ':' in host_part and host_part.rsplit(':', 1)[-1].isdigit()
    if not has_port:
        site = f'{site}:{int(port)}'
    return site.rstrip('/')


def _build_session(config):
    """拼装 unified_msg_origin：优先 target_session，否则 平台:群:群号。"""
    target = str(config.get('target_session') or '').strip()
    if target:
        return target
    group = str(config.get('group_id') or '').strip()
    if not group:
        return ''
    platform = str(config.get('platform') or 'aiocqhttp').strip() or 'aiocqhttp'
    return f'{platform}:GroupMessage:{group}'


def _sender_name(event):
    for name in ('get_sender_name', 'get_sender_nickname'):
        func = getattr(event, name, None)
        if callable(func):
            try:
                value = func()
            except Exception:
                continue
            if value:
                return str(value)
    return ''


@register(
    PLUGIN_NAME,
    'kute0213',
    '滨海小镇官网消息桥：拉取官网消息推送到群，并回传管理员动作',
    '2.0.0',
)
class BhxzBridge(Star):
    """官网 ↔ 群 的消息桥（协议 v2）。"""

    def __init__(self, context: Context, config: dict = None):
        super().__init__(context)
        self.config = config or {}
        self.admin = AdminResolver(self.config)
        self.client = None
        self.poller = None
        self._session = None
        self._seen = {}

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
        self.client = SiteClient(
            _build_base_url(self.config),
            self.config.get('token'),
            self._session,
        )
        self.poller = MessagePoller(
            self.client,
            self._send_message,
            logger,
            supports_command=bool(self.config.get('supports_command', True)),
            native_buttons=bool(self.config.get('native_buttons', True)),
            interval=int(self.config.get('poll_interval') or 10),
        )
        self.poller.start()
        logger.info(
            f'[{PLUGIN_NAME}] 已启动，官网 {self.client.base_url}，'
            f'目标会话 {_build_session(self.config)}'
        )

    async def terminate(self):
        if self.poller:
            await self.poller.stop()
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        logger.info(f'[{PLUGIN_NAME}] 已停止')

    # ------------------------------------------------------------------
    # 平台发送
    # ------------------------------------------------------------------
    async def _send_message(self, message):
        """把一条协议消息发到群里：原生按钮优先，文本指令 / 链接回退。"""
        chain, native = build_message_chain(
            message,
            supports_command=bool(self.config.get('supports_command', True)),
            native_buttons=bool(self.config.get('native_buttons', True)),
            fmt=self._message_format(),
        )
        await self.context.send_message(_build_session(self.config), chain)
        return native

    def _platform_name(self):
        """推断目标会话所属平台标识（用于选择文案格式）。"""
        session = _build_session(self.config) or ''
        prefix = session.split(':')[0]
        try:
            for inst in self.context.platform_manager.get_insts():
                meta = inst.meta()
                if getattr(meta, 'id', '') == prefix:
                    return getattr(meta, 'name', '') or ''
        except Exception:
            pass
        return prefix

    def _message_format(self):
        """文案格式：``auto`` 按平台能力选 Markdown / 纯文本。"""
        mode = str(self.config.get('message_format') or 'auto').strip().lower()
        if mode in ('markdown', 'text'):
            return mode
        return 'markdown' if supports_markdown(self._platform_name()) else 'text'

    # ------------------------------------------------------------------
    # 指令：/bhxz status | /bhxz review <category> <id> <approve|reject>
    # ------------------------------------------------------------------
    @filter.command('bhxz')
    async def bhxz(self, event: AstrMessageEvent):
        parts = (event.message_str or '').split()
        args = parts[1:] if parts and parts[0].lstrip('/').startswith('bhxz') else parts

        if args and args[0] in ('review', '审核'):
            yield event.plain_result(await self._handle_review(event, args[1:]))
            return

        targets = _build_session(self.config) or '（未配置）'
        fmt = 'Markdown' if self._message_format() == 'markdown' else '纯文本'
        yield event.plain_result(
            f'滨海小镇消息桥 v2\n'
            f'· 官网：{self.client.base_url if self.client else "未初始化"}\n'
            f'· 目标会话：{targets}\n'
            f'· 拉取间隔：{max(3, int(self.config.get("poll_interval") or 10))} 秒（长轮询，有新消息立即返回）\n'
            f'· 文案格式：{fmt}（可用 message_format 固定为 markdown / text）\n'
            f'· 原生按钮：{"开启" if self.config.get("native_buttons", True) else "关闭"}\n'
            f'· 管理员判定：{"平台权限 + 名单" if self.config.get("trust_platform_admin", True) else "仅名单"}\n'
            f'· 审核指令：/bhxz review <分类> <编号> <approve|reject>'
        )

    async def _handle_review(self, event, args):
        """处理文本指令：先判定管理员，再回传官网执行。"""
        action = parse_review_command(args)
        if not action:
            return '用法：/bhxz review <分类> <编号> <approve|reject>'
        return await self._submit_action(event, action, content=event.message_str or '')

    # ------------------------------------------------------------------
    # 原生按钮回调（QQ 官方 / KOOK / 钉钉等支持按钮的平台）
    # ------------------------------------------------------------------
    @filter.button_action()
    async def on_button_action(self, event: AstrMessageEvent):
        """按钮点击 → 发送端判定身份 → 回传官网执行 → 把结果显示给点击者。"""
        getter = getattr(event, 'get_button_interaction', None)
        interaction = getter() if callable(getter) else None
        data = interaction.data if interaction and isinstance(interaction.data, dict) else {}
        action = data.get('action') if isinstance(data.get('action'), dict) else None
        if not action:
            return
        text = await self._submit_action(
            event, action, content=str(data.get('command') or data.get('label') or ''))
        if text:
            yield event.plain_result(text)

    async def _submit_action(self, event, action, content=''):
        """统一的动作提交：判定管理员 → 回传官网 → 返回可读结果。"""
        if not self.client:
            return '消息通道未启动，请检查插件配置'
        if not self.admin.is_admin(event):
            return '仅管理员可以执行该操作'

        try:
            reply = await self.client.report(
                content=content,
                sender=_sender_name(event),
                sender_id=sender_id_of(event),
                group_id=str(self.config.get('group_id') or ''),
                is_admin=True,
                action=action,
                category='action',
            )
        except Exception as exc:
            return f'回传官网失败：{exc}'

        message = normalize(reply)
        return render_text(message) or '已提交官网处理'

    # ------------------------------------------------------------------
    # 群消息上报（可选）
    # ------------------------------------------------------------------
    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        if not self.config.get('upload_group_messages', False) or not self.client:
            return
        try:
            text = (event.message_str or '').strip()
            if not text:
                return
            ignore = [p for p in str(self.config.get('upload_ignore_prefix') or '').split(',') if p]
            if any(text.startswith(p) for p in ignore):
                return

            key = f'{event.unified_msg_origin}|{text}'
            now = time.time()
            if now - self._seen.get(key, 0) < 3:
                return
            self._seen[key] = now
            if len(self._seen) > 500:
                self._seen.clear()

            reply = await self.client.report(
                content=text,
                sender=_sender_name(event),
                sender_id=sender_id_of(event),
                group_id=str(self.config.get('group_id') or ''),
                is_admin=self.admin.is_admin(event),
            )
            message = normalize(reply)
            return render_text(message) or None
        except Exception as exc:
            logger.warning(f'[{PLUGIN_NAME}] 上报群消息异常: {exc}')
