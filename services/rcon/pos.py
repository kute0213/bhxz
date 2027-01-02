"""坐标应答解析 —— 供 RCON 相关业务统一复用。

`/data get entity <玩家> Pos` 的回传示例：

    XCZSS has the following entity data: [50000.39276052492d, 61.0d, -49794.751065425844d]

假人（BOT）审批后的坐标校验、玩家坐标获取等都走这里，避免各写一份正则。
"""

import math
import re

_POS_RE = re.compile(
    r'\[\s*(-?\d+(?:\.\d+)?)d?\s*,\s*(-?\d+(?:\.\d+)?)d?\s*,\s*(-?\d+(?:\.\d+)?)d?\s*\]'
)

# 判定「生成位置正确」的容差（方块）：Carpet 会把假人贴到方块中心，允许 1 格偏差
SPAWN_TOLERANCE = 1.5


def parse_pos_response(resp):
    """从 `/data get entity <玩家> Pos` 的应答中解析坐标，失败返回 None。"""
    if not resp or (isinstance(resp, str) and resp.startswith('RCON ')):
        return None
    match = _POS_RE.search(resp)
    if not match:
        return None
    return (float(match.group(1)), float(match.group(2)), float(match.group(3)))


def position_matches(actual, target, tolerance=SPAWN_TOLERANCE):
    """判断实际坐标是否落在目标坐标的容差范围内。"""
    if not actual or not target:
        return False
    try:
        return all(
            math.isfinite(float(a)) and abs(float(a) - float(t)) <= tolerance
            for a, t in zip(actual, target)
        )
    except (TypeError, ValueError):
        return False


def format_position(coords):
    """把坐标格式化成 ``x, y, z``（保留三位小数）。"""
    if not coords:
        return '-'
    return ', '.join(f'{float(v):.3f}' for v in coords)
