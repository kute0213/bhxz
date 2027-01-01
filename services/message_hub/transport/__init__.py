"""传输层：消息的收发流程。

* :mod:`inbound`  —— 群 → 官网：请求解析（``parse_inbound``）与回复构造；
* :mod:`outbound` —— 官网 → 群：入队（``push``）、拉取与长轮询（``collect``）。

这一层只做「流程编排与边界处理」，不实现业务动作（见 ``actions``）
也不碰存储细节（见 ``store``）。
"""

from .inbound import InboundMessage, as_bool, parse_inbound
from .outbound import MAX_WAIT_SECONDS, collect, push

__all__ = [
    'InboundMessage', 'parse_inbound', 'as_bool',
    'push', 'collect', 'MAX_WAIT_SECONDS',
]
