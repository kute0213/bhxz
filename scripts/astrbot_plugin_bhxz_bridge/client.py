"""官网 HTTP 客户端：唯一与官网通信的出口。

所有请求带 ``Authorization: Bearer <Token>``；失败只抛异常，由调用方决定重试。
"""

import aiohttp


class SiteClient:
    def __init__(self, base_url, token, session=None):
        self.base_url = str(base_url or '').rstrip('/')
        self.token = str(token or '').strip()
        self._session = session

    @property
    def endpoint(self):
        return f'{self.base_url}/api/bot/messages'

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.token}',
            'Accept': 'application/json',
        }

    async def _request(self, method, params=None, json=None, timeout=15):
        """发一次请求，返回 (status, json_data)。"""
        kwargs = {
            'headers': self._headers(),
            'timeout': aiohttp.ClientTimeout(total=timeout),
        }
        if params:
            kwargs['params'] = params
        if json is not None:
            kwargs['json'] = json
        async with self._session.request(method, self.endpoint, **kwargs) as resp:
            data = await resp.json(content_type=None)
            return resp.status, data

    async def pull(self, limit=20, wait=0):
        """拉取待发送消息（wait > 0 时官网会挂起，有新消息立即返回）。"""
        status, data = await self._request(
            'GET', params={'limit': limit, 'wait': max(0, int(wait))},
            timeout=wait + 15,
        )
        if status != 200:
            raise RuntimeError(f'拉取失败 HTTP {status}')
        return (data or {}).get('messages') or []

    async def report(self, content, sender='', sender_id='', group_id='',
                     is_admin=False, action=None, category='notice'):
        """上报群消息或回传按钮动作，返回官网的回复消息体。"""
        body = {
            'content': content,
            'sender': sender,
            'sender_id': sender_id,
            'group_id': group_id,
            'is_admin': bool(is_admin),
            'category': category,
        }
        if action:
            body['action'] = action
        status, data = await self._request('POST', json=body)
        if status == 401:
            raise RuntimeError('认证失败：Token 无效')
        if status == 503:
            raise RuntimeError('官网消息通道未启用')
        if status != 200:
            raise RuntimeError(f'上报失败 HTTP {status}')
        return (data or {}).get('message') or {}
