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
