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
