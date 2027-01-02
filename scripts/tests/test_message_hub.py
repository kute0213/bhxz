"""消息中心回归测试：Token 认证、拉取即标记、入站落库、待审核推送开关。"""

import config
import pytest

import app as app_module
from services.message_hub import store

TOKEN = 'test-token-abcdef123456'


def _fake_config(values):
    """构造一个 key → value 的假配置读取函数。"""

    def reader(key, default=None):
        return values.get(key, default)

    return reader


@pytest.fixture(scope='module')
def client():
    app_module.app.config['TESTING'] = True
    return app_module.app.test_client()


@pytest.fixture
def bot_env(monkeypatch):
    """启用消息通道并注入 Token；测试结束后清理队列。"""
    import services.message_hub as hub

    values = {
        'BOT_MESSAGE_ENABLED': True,
        'BOT_MESSAGE_TOKEN': TOKEN,
        'BOT_NOTIFY_PENDING': True,
        'BOT_SITE_URL': 'http://127.0.0.1:5000',
        'BOT_MESSAGE_QUEUE_LIMIT': 200,
    }
    monkeypatch.setattr(hub, 'get_config_value', _fake_config(values))

    def patched(key, default=None):
        return values.get(key, default)

    monkeypatch.setattr(config, 'get_config_value', patched)
    store.clear_messages()
    yield values
    store.clear_messages()


def test_requires_token(client, bot_env):
    """缺少或错误的 Token 一律 401。"""
    assert client.get('/api/bot/messages').status_code == 401
    assert client.get('/api/bot/messages',
                      headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert client.get('/api/bot/messages',
                      headers={'X-Bot-Token': 'wrong'}).status_code == 401


def test_disabled_channel_returns_503(client, monkeypatch):
    """通道未启用时返回 503，而不是静默成功。"""
    import services.message_hub as hub

    monkeypatch.setattr(hub, 'get_config_value',
                        _fake_config({'BOT_MESSAGE_ENABLED': False,
                                      'BOT_MESSAGE_TOKEN': TOKEN}))
    resp = client.get('/api/bot/messages',
                      headers={'Authorization': f'Bearer {TOKEN}'})
    assert resp.status_code == 503


def test_pull_marks_messages_as_sent(client, bot_env):
    """拉取后立即标记已发送，第二次拉取不会重复返回同一条消息。"""
    message_id = store.enqueue('新的待审核内容', title='[待审核] 测试', category='pending_guide')
    assert message_id

    headers = {'Authorization': f'Bearer {TOKEN}'}
    first = client.get('/api/bot/messages', headers=headers).get_json()
    assert first['success'] is True
    assert first['count'] >= 1
    assert any(m['id'] == message_id for m in first['messages'])
    assert first['messages'][0]['content']

    second = client.get('/api/bot/messages', headers=headers).get_json()
    assert all(m['id'] != message_id for m in second['messages'])


def test_incoming_message_is_stored(client, bot_env):
    """机器人上报的群消息会以 in / received 状态落库。"""
    resp = client.post('/api/bot/messages', json={
        'content': '群里的消息',
        'sender': '测试用户',
        'group_id': '123456',
    }, headers={'X-Bot-Token': TOKEN})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['success'] is True

    rows = store.list_messages(direction='in', limit=10)
    assert any(r['content'] == '群里的消息' and r['status'] == 'received' for r in rows)


def test_endpoint_accepts_bearer_and_bot_token(client, bot_env):
    """两种认证头都能通过。"""
    for header in ({'Authorization': f'Bearer {TOKEN}'}, {'X-Bot-Token': TOKEN}):
        assert client.get('/api/bot/messages', headers=header).status_code == 200


def test_notify_pending_respects_switch(client, bot_env):
    """待审核推送受 BOT_NOTIFY_PENDING 控制。"""
    from services.message_hub import notify_pending

    bot_env['BOT_NOTIFY_PENDING'] = False
    notify_pending('pending_guide', '关闭时不推送', '作者')
    assert store.count_messages('out') == 0

    bot_env['BOT_NOTIFY_PENDING'] = True
    notify_pending('pending_music', '开启时推送', '作者', action='申请公开')
    rows = store.list_messages(direction='out', limit=10)
    assert len(rows) == 1
    assert rows[0]['category'] == 'pending_music'
    assert '申请公开' in rows[0]['content']


def test_admin_page_requires_login(client):
    """消息中心页面只对管理员开放。"""
    resp = client.get('/admin/messages')
    assert resp.status_code in (301, 302, 401, 403)


def test_messages_live_in_dedicated_duckdb():
    """消息必须存放在独立 DuckDB 库，而不是主站 SQLite。"""
    from services.message_hub import store

    assert store.DB_PATH.endswith('message_hub.duckdb')
    assert 'uploads' in store.DB_PATH.replace('\\', '/')
    # 主站建表语句里不再包含 bot_messages
    from core.db import schema
    source = open(schema.__file__, encoding='utf-8').read()
    assert 'CREATE TABLE IF NOT EXISTS bot_messages' not in source


def test_bot_category_switch(bot_env):
    """每个待审核类型都有独立的群消息开关。"""
    from services.message_hub import notify_pending

    bot_env['BOT_NOTIFY_GUIDE'] = False
    notify_pending('pending_guide', '关闭的指南', '作者')
    notify_pending('pending_music', '开启的音频', '作者')

    categories = [row['category'] for row in store.list_messages('out', 10)]
    assert 'pending_guide' not in categories
    assert 'pending_music' in categories


def test_pending_email_switch(bot_env, monkeypatch):
    """邮件通道与群消息通道分开控制，且支持按类型开关。"""
    import services.mail as mail

    calls = []
    monkeypatch.setattr(mail, 'notify_admins', lambda s, b, h: calls.append(s))

    bot_env['EMAIL_NOTIFY_PENDING'] = False
    mail.notify_admins_pending('pending_guide', '主题', '正文', '<p></p>')
    assert calls == []

    bot_env['EMAIL_NOTIFY_PENDING'] = True
    bot_env['EMAIL_NOTIFY_GUIDE'] = False
    mail.notify_admins_pending('pending_guide', '主题', '正文', '<p></p>')
    assert calls == []

    bot_env['EMAIL_NOTIFY_GUIDE'] = True
    mail.notify_admins_pending('pending_guide', '主题', '正文', '<p></p>')
    assert calls == ['主题']


def test_cleanup_expired_messages(bot_env):
    """按保留天数清理历史消息，0 表示不清理。"""
    from datetime import datetime, timedelta

    from services.message_hub import cleanup_expired

    store.enqueue('过期消息')
    old = datetime.now() - timedelta(days=40)
    with store._conn_lock:
        store._get_conn().execute(
            "UPDATE bot_messages SET created_at = ?", (old,))

    assert cleanup_expired(0) == 0
    assert store.count_messages() == 1
    assert cleanup_expired(30) == 1
    assert store.count_messages() == 0


def test_long_poll_returns_as_soon_as_message_arrives(client, bot_env):
    """wait 长轮询：无消息时挂起，一旦有新消息立即返回（不等满超时）。"""
    import threading
    import time

    threading.Timer(0.3, lambda: store.enqueue('稍后到达的消息')).start()
    started = time.time()
    resp = client.get('/api/bot/messages?wait=3',
                      headers={'Authorization': f'Bearer {TOKEN}'})
    elapsed = time.time() - started

    data = resp.get_json()
    assert data['count'] == 1
    assert data['messages'][0]['content'] == '稍后到达的消息'
    assert elapsed < 2.5, f'长轮询未提前返回: {elapsed:.2f}s'


def test_review_target_mapping():
    """待审核消息能给出同意 / 驳回地址，音频走同一端点用请求体区分。"""
    from services.message_hub import review_target

    guide = review_target('pending_guide', 123)
    assert guide['approve_url'] == '/admin/guides/123/approve'
    assert guide['reject_url'] == '/admin/guides/123/reject'
    assert guide['action_body'] is False

    music = review_target('pending_music', '456')
    assert music['approve_url'] == music['reject_url'] == '/admin/music/456/review'
    assert music['action_body'] is True

    bot = review_target('pending_bot', 9)
    assert bot['approve_url'] == '/admin/api/bots/9/approve'

    account = review_target('pending_game_account', 8)
    assert account['approve_url'].endswith('/admin/api/game-accounts/applications/8/approve')

    assert review_target('notice', 1) is None
    assert review_target('pending_guide', None) is None


def test_incoming_message_reports_admin_flag(client, bot_env):
    """v2：管理员身份由发送端判定，官网原样信任并回显在 meta 中。"""
    headers = {'X-Bot-Token': TOKEN}

    data = client.post('/api/bot/messages', json={
        'content': '管理员消息', 'sender': '群主', 'is_admin': True,
    }, headers=headers).get_json()
    assert data['is_admin'] is True
    assert data['message']['meta']['is_admin'] is True

    data = client.post('/api/bot/messages', json={
        'content': '普通用户消息', 'sender': '路人', 'is_admin': False,
    }, headers=headers).get_json()
    assert data['is_admin'] is False
    assert data['message']['meta']['is_admin'] is False

    # 未提供时默认为普通用户（宁严勿宽）
    data = client.post('/api/bot/messages', json={
        'content': '未标注身份', 'sender': '匿名',
    }, headers=headers).get_json()
    assert data['is_admin'] is False

    data = client.post('/api/bot/messages',
                       json={'content': '陌生人消息', 'sender': '陌生人', 'is_admin': False},
                       headers=headers).get_json()
    assert data['is_admin'] is False


def test_pull_returns_unified_json_message(client, bot_env):
    """拉取到的每条消息都带统一 JSON 消息体（文本 + 按钮 + meta）。"""
    from services.message_hub import notify_pending

    notify_pending('pending_guide', '统一消息', '作者', item_id=42)
    data = client.get('/api/bot/messages',
                      headers={'Authorization': f'Bearer {TOKEN}'}).get_json()
    item = data['messages'][0]
    body = item['message']

    assert body['version'] == 2
    assert body['type'] == 'text'
    assert body['text'].strip()
    assert body['meta']['category'] == 'pending_guide'
    assert body['meta']['item_id'] == 42

    assert body['buttons'], '待审核消息应带审核按钮'
    button = body['buttons'][0]
    assert body['version'] == 2
    assert button['label'] in ('同意', '驳回')
    # 双套：reply 指令优先，url 作为回退
    assert button['reply']['action']['type'] == 'review'
    assert button['reply']['command'].startswith('/bhxz review ')
    assert button['url'].endswith('/admin/messages')


def test_normalize_message_accepts_legacy_payload():
    """旧格式 payload（无 meta 包裹）也能归一成合法消息体。"""
    from services.message_hub import normalize_message

    legacy = '{"category": "pending_music", "item_id": 7, "title": "旧消息"}'
    body = normalize_message(legacy, '兜底文本')
    assert body['meta']['category'] == 'pending_music'
    assert body['meta']['item_id'] == 7
    assert body['text'] == '兜底文本'

    plain = normalize_message('', '只有文本')
    assert plain['version'] == 2 and plain['buttons'] == []
    assert plain['text'] == '只有文本'


def test_reply_message_carries_admin_meta(client, bot_env):
    """v2：回复同样使用统一 JSON，meta.is_admin 由发送端判定并原样回显。"""
    data = client.post('/api/bot/messages',
                       json={'content': '执行指令', 'sender': '群主', 'is_admin': True},
                       headers={'X-Bot-Token': TOKEN}).get_json()
    reply = data['message']
    assert reply['version'] == 2
    assert reply['meta']['is_admin'] is True


def _load_plugin_module(name):
    """直接加载插件里的纯 Python 模块（绕过需要 astrbot 的 __init__）。"""
    import importlib.util
    from pathlib import Path

    path = (Path(__file__).resolve().parents[2] / 'scripts'
            / 'astrbot_plugin_bhxz_bridge' / f'{name}.py')
    spec = importlib.util.spec_from_file_location(f'bhxz_{name}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_protocol_button_prefers_reply_then_url():
    """按钮双套：优先指令，平台不支持时回退链接。"""
    protocol = _load_plugin_module('protocol')
    message = protocol.normalize({
        'version': 2,
        'text': '正文',
        'buttons': [{
            'id': 'approve', 'label': '同意',
            'reply': {'command': '/bhxz review pending_guide 1 approve',
                      'action': {'type': 'review'}},
            'url': 'https://site/admin/messages',
        }],
    })

    with_command = protocol.render_text(message, supports_command=True)
    assert '/bhxz review pending_guide 1 approve' in with_command
    assert 'https://site/admin/messages' not in with_command

    without_command = protocol.render_text(message, supports_command=False)
    assert 'https://site/admin/messages' in without_command


def test_protocol_parses_review_command():
    """发送端把按钮指令解析成官网动作。"""
    protocol = _load_plugin_module('protocol')
    action = protocol.parse_review_command(['pending_music', '7', 'reject'])
    assert action == {
        'type': 'review',
        'payload': {'category': 'pending_music', 'item_id': 7, 'decision': 'reject'},
    }
    assert protocol.parse_review_command(['pending_music', 'x', 'reject']) is None
    assert protocol.parse_review_command(['a', '1']) is None


def test_plugin_admin_resolver():
    """管理员判定在发送端完成：平台标识优先，其次配置名单。"""
    admin_mod = _load_plugin_module('admin')

    class Event:
        def __init__(self, is_admin=None, uid='1001'):
            if is_admin is not None:
                self.is_admin = is_admin
            self._uid = uid

        def get_sender_id(self):
            return self._uid

    resolver = admin_mod.AdminResolver({'admin_ids': '1001, 2002'})
    assert resolver.is_admin(Event(is_admin=False)) is False
    assert resolver.is_admin(Event(is_admin=True, uid='999')) is True
    assert resolver.is_admin(Event(uid='2002')) is True
    assert resolver.is_admin(Event(uid='3003')) is False

    strict = admin_mod.AdminResolver({'admin_ids': '3003', 'trust_platform_admin': False})
    assert strict.is_admin(Event(is_admin=True, uid='3003')) is True
    assert strict.is_admin(Event(is_admin=True, uid='1001')) is False


def test_action_requires_admin_flag(client, bot_env):
    """动作执行：发送端未标记管理员时直接拒绝，且不触碰业务数据。"""
    resp = client.post('/api/bot/messages', json={
        'content': '/bhxz review pending_guide 1 approve',
        'sender': '路人',
        'is_admin': False,
        'action': {'type': 'review',
                   'payload': {'category': 'pending_guide', 'item_id': 1,
                               'decision': 'approve'}},
    }, headers={'Authorization': f'Bearer {TOKEN}'})
    data = resp.get_json()

    assert resp.status_code == 200
    assert data['message']['meta']['action_ok'] is False
    assert '仅管理员' in data['message']['text']


def test_unknown_action_returns_message(client, bot_env):
    """未知动作不会抛异常，而是返回可读的回复消息。"""
    resp = client.post('/api/bot/messages', json={
        'content': 'do something',
        'is_admin': True,
        'action': {'type': 'unknown'},
    }, headers={'X-Bot-Token': TOKEN})
    data = resp.get_json()

    assert data['success'] is True
    assert data['message']['meta']['action_ok'] is False
    assert '不支持的动作' in data['message']['text']


def test_actions_reuse_running_app():
    """动作执行层必须复用运行中的应用实例，不能在 python app.py 下二次导入。

    以 ``python app.py`` 启动时入口模块是 ``__main__``，``from app import app``
    会把整个 app.py 重新执行一遍（第二个 Flask 实例 + 第二套后台任务），
    进而让群内审核报「审核执行失败」。
    """
    import re
    from services.message_hub import actions

    source = open(actions.__file__, encoding='utf-8').read()
    assert not re.search(r'(?m)^\s*from app import', source)
    assert not re.search(r'(?m)^\s*import app\b', source)

    with app_module.app.app_context():
        assert actions._running_app() is app_module.app


def test_action_executes_review_in_process():
    """管理员动作在进程内调用业务视图，真实改动业务数据。"""
    from core.db import get_db
    from services.message_hub.actions import execute_review

    conn = get_db()
    admin = conn.execute(
        "SELECT id, username FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    if not admin:
        conn.close()
        pytest.skip('测试库中没有管理员账号')
    music_id = 987654399
    conn.execute(
        "INSERT INTO music (id, user_id, username, title, file_path, status,"
        " created_at, tags) VALUES (?,?,?,?,?,?,datetime('now'),'')",
        (music_id, admin['id'], admin['username'], '动作执行测试',
         'uploads/music/none.mp3', 1),
    )
    conn.commit()
    conn.close()

    try:
        success, text = execute_review('pending_music', music_id, 'approve')
        assert success is True
        assert '同意成功' in text

        conn = get_db()
        status = conn.execute(
            "SELECT status FROM music WHERE id = ?", (music_id,)
        ).fetchone()['status']
        conn.close()
        assert status == 2
    finally:
        conn = get_db()
        conn.execute("DELETE FROM music WHERE id = ?", (music_id,))
        conn.commit()
        conn.close()


def test_inbound_parse_normalizes_fields():
    """入站解析统一处理别名、布尔值、长度与缺省分类。"""
    from services.message_hub import parse_inbound

    inbound = parse_inbound({
        'text': '  群里的话  ',
        'sender_id': '10086',
        'is_admin': 'true',
        'group_id': 123456,
    })
    assert inbound.content == '群里的话'
    assert inbound.sender == '10086'
    assert inbound.is_admin is True
    assert inbound.group_id == '123456'
    assert inbound.category == 'notice'
    assert inbound.meta()['is_admin'] is True
    assert inbound.reply('').get('version') == 2

    action_only = parse_inbound({'action': {'type': 'review', 'payload': {}}})
    assert action_only.is_empty is False
    assert action_only.category == 'action'
    assert action_only.storage_text == '[动作] review'

    blank = parse_inbound({})
    assert blank.is_empty is True


def test_outbound_push_serializes_v2(bot_env):
    """出站消息统一序列化成 v2 并可从队列拉取。"""
    from services.message_hub import normalize_message, push
    from services.message_hub.store import clear_messages, pull_pending

    clear_messages()
    push('正文', title='标题', category='notice',
         meta={'system': True},
         buttons=[{'label': '同意', 'reply': {'command': '/x'}, 'url': 'https://e'}])

    rows = pull_pending(5)
    assert len(rows) == 1
    body = normalize_message(rows[0]['payload'], rows[0]['content'])
    assert body['version'] == 2
    assert body['text'] == '正文'
    assert body['buttons'][0]['label'] == '同意'
    assert body['meta']['system'] is True
    clear_messages()


def test_button_mode_prefers_reply_then_url():
    """按钮落地顺序：回复内容 → 链接 → 跳过。"""
    from services.message_hub import button_mode

    both = {'label': '同意', 'reply': {'command': '/x', 'action': {}}, 'url': 'https://e'}
    assert button_mode(both)[0] == 'reply'
    assert button_mode(both, supports_command=False) == ('url', 'https://e')

    url_only = {'label': '前往', 'reply': None, 'url': 'https://e'}
    assert button_mode(url_only) == ('url', 'https://e')
    assert button_mode({'label': '空', 'reply': None, 'url': ''}) == ('none', None)


def test_custom_action_can_be_registered(bot_env):
    """动作层是注册表：新增动作不需要改路由。"""
    from services.message_hub import execute_action, register_action

    @register_action('echo-test')
    def _echo(payload, operator=''):
        return True, f"pong:{payload.get('value')}:{operator}"

    ok, text = execute_action(
        {'type': 'echo-test', 'payload': {'value': 1}}, operator='群友')
    assert ok is True
    assert text == 'pong:1:群友'


def test_plugin_native_buttons_use_action_row():
    """插件把协议按钮转成平台原生按钮，并把指令写进 fallback_text。"""

    class FakeButton:
        class Style:
            DEFAULT = 'default'
            PRIMARY = 'primary'
            DANGER = 'danger'

        class CallbackAction:
            def __init__(self, data):
                self.data = data

        class UrlAction:
            def __init__(self, url):
                self.url = url

        def __init__(self, id, label, action, style):
            self.id = id
            self.label = label
            self.action = action
            self.style = style

    class FakeActionRow:
        def __init__(self, buttons, fallback_text=None):
            self.buttons = buttons
            self.fallback_text = fallback_text

    module = _load_plugin_module('native')
    module.Button = FakeButton
    module.ActionRow = FakeActionRow

    message = {
        'text': '正文',
        'buttons': [
            {'id': 'approve', 'label': '同意', 'style': 'primary',
             'reply': {'command': '/bhxz review pending_guide 42 approve',
                       'action': {'type': 'review'}},
             'url': 'https://site/admin/messages'},
            {'id': 'site', 'label': '后台', 'style': 'secondary',
             'reply': None, 'url': 'https://site/admin/messages'},
        ],
    }
    rows = module.build_action_rows(message)
    assert len(rows) == 1
    row = rows[0]
    assert row.buttons[0].action.data['command'].startswith('/bhxz review ')
    assert row.buttons[0].style == 'primary'
    assert row.buttons[1].action.url == 'https://site/admin/messages'
    assert '/bhxz review pending_guide 42 approve' in row.fallback_text

    module.Button = None
    module.ActionRow = None
    assert module.build_action_rows(message) == []


def test_message_carries_markdown_and_plain_variants(bot_env):
    """同一条消息同时下发 Markdown 与纯文本两套文案。"""
    from services.message_hub import normalize_message, notify_pending
    from services.message_hub.store import clear_messages, pull_pending

    clear_messages()
    notify_pending('pending_guide', '测试指南', '张三', item_id=7)

    row = pull_pending(1)[0]
    body = normalize_message(row['payload'], row['content'])
    assert body['text'].startswith('【待审核 · 服务器指南】')
    assert '**' not in body['text'], '纯文本版本不应带 Markdown 标记'
    assert body['markdown'].startswith('**【待审核 · 服务器指南】**')
    assert '[管理后台](' in body['markdown']
    clear_messages()


def test_plugin_renders_markdown_and_plain():
    """插件按格式渲染：Markdown 用下发版本，纯文本不带标记。"""
    module = _load_plugin_module('protocol')
    message = {
        'text': '纯文本正文',
        'markdown': '**Markdown 正文**',
        'buttons': [
            {'label': '同意',
             'reply': {'command': '/bhxz review pending_guide 1 approve', 'action': {}},
             'url': 'https://site/admin/messages'},
            {'label': '后台', 'reply': None, 'url': 'https://site/admin/messages'},
        ],
    }

    plain = module.render(message, 'text')
    assert '纯文本正文' in plain
    assert '[同意] /bhxz review pending_guide 1 approve' in plain
    assert '[后台] https://site/admin/messages' in plain
    assert '**' not in plain and '`' not in plain

    md = module.render(message, 'markdown')
    assert '**Markdown 正文**' in md
    assert '**同意**：`/bhxz review pending_guide 1 approve`' in md
    assert '**[后台](https://site/admin/messages)**' in md
