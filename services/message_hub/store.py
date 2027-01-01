"""消息中心存储层 —— bot_messages 表的全部读写。

表结构（见 core/db/schema.py）：
    direction  out（官网 → 群）/ in（群 → 官网）
    status     pending（待发送）/ sent（已发送）/ received（已接收）/ failed（发送失败）
    category   业务分类：pending_guide / pending_music / pending_building / pending_background / test / notice

约定：
  - 主键统一雪花 ID（core/shared/snowflake.next_id）
  - 写操作使用 transaction()，读操作使用 get_db() 并自行 close()
  - 所有时间字段为 'YYYY-MM-DD HH:MM:SS' 文本，便于直接展示
"""

from datetime import datetime

from core.db import get_db, transaction
from core.shared.snowflake import next_id
from core.system.logger import log_module, register_module_log

register_module_log('message_hub')

# 方向
DIR_OUT = 'out'
DIR_IN = 'in'
# 状态
STATUS_PENDING = 'pending'
STATUS_SENT = 'sent'
STATUS_RECEIVED = 'received'
STATUS_FAILED = 'failed'


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def enqueue(content, title='', category='notice', channel='group', payload=''):
    """把一条「官网 → 群」的消息写入待发送队列，返回消息 ID（失败返回 0）。"""
    content = (content or '').strip()
    if not content:
        return 0
    now = _now()
    message_id = next_id()
    # 队列上限在事务外读取：get_config_value 会另开数据库连接，
    # 放进写事务里容易触发 database is locked。
    limit = _queue_limit()
    try:
        with transaction() as conn:
            conn.execute(
                """
                INSERT INTO bot_messages
                (id, direction, channel, category, title, content, payload,
                 status, error, sender, created_at, updated_at)
                VALUES (?, 'out', ?, ?, ?, ?, ?, 'pending', '', '', ?, ?)
                """,
                (message_id, channel, category, title, content, payload, now, now),
            )
            # 队列上限：超出后丢弃最旧的待发送消息，避免机器人离线时无限堆积
            if limit > 0:
                conn.execute(
                    """
                    DELETE FROM bot_messages
                    WHERE direction = 'out' AND status = 'pending'
                      AND id NOT IN (
                          SELECT id FROM bot_messages
                          WHERE direction = 'out' AND status = 'pending'
                          ORDER BY id DESC LIMIT ?
                      )
                    """,
                    (limit,),
                )
        log_module('message_hub', 'INFO', 'MessageStore',
                   f'入队消息 {message_id}（{category}）')
        return message_id
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'入队消息失败: {e}')
        return 0


def pull_pending(limit=20):
    """取出最多 limit 条待发送消息，并标记为已发送，返回消息列表。"""
    limit = max(1, min(int(limit or 20), 100))
    rows = []
    now = _now()
    try:
        with transaction() as conn:
            rows = conn.execute(
                """
                SELECT id, channel, category, title, content, payload, created_at
                FROM bot_messages
                WHERE direction = 'out' AND status = 'pending'
                ORDER BY id ASC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            if rows:
                ids = [row['id'] for row in rows]
                placeholders = ','.join('?' for _ in ids)
                conn.execute(
                    f"UPDATE bot_messages SET status = 'sent', updated_at = ? "
                    f"WHERE id IN ({placeholders})",
                    [now] + ids,
                )
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'拉取待发送消息失败: {e}')
        return []
    return [dict(row) for row in rows]


def record_incoming(content, sender='', channel='group', category='notice',
                    title='', payload=''):
    """记录一条「群 → 官网」的入站消息（当前仅落库展示，用于后续扩展）。"""
    content = (content or '').strip()
    if not content:
        return 0
    now = _now()
    message_id = next_id()
    try:
        with transaction() as conn:
            conn.execute(
                """
                INSERT INTO bot_messages
                (id, direction, channel, category, title, content, payload,
                 status, error, sender, created_at, updated_at)
                VALUES (?, 'in', ?, ?, ?, ?, ?, 'received', '', ?, ?, ?)
                """,
                (message_id, channel, category, title, content, payload, sender, now, now),
            )
        return message_id
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'记录入站消息失败: {e}')
        return 0


def list_messages(direction=None, limit=50, offset=0):
    """分页列出消息（direction 为空表示全部），按时间倒序。"""
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    sql = ("SELECT id, direction, channel, category, title, content, status, "
           "error, sender, created_at, updated_at FROM bot_messages")
    params = []
    if direction in (DIR_OUT, DIR_IN):
        sql += " WHERE direction = ?"
        params.append(direction)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    conn = get_db()
    try:
        rows = conn.execute(sql, params).fetchall()
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'读取消息列表失败: {e}')
        rows = []
    finally:
        conn.close()
    return [dict(row) for row in rows]


def count_messages(direction=None):
    """统计消息条数（direction 为空表示全部）。"""
    conn = get_db()
    try:
        if direction in (DIR_OUT, DIR_IN):
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM bot_messages WHERE direction = ?",
                (direction,),
            ).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) AS c FROM bot_messages").fetchone()
        return int(row['c']) if row else 0
    except Exception:
        return 0
    finally:
        conn.close()


def stats():
    """返回消息中心概览：待发送 / 已发送 / 已接收 条数。"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT direction, status, COUNT(*) AS c FROM bot_messages "
            "GROUP BY direction, status"
        ).fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()

    result = {'pending': 0, 'sent': 0, 'received': 0, 'in': 0, 'out': 0}
    for row in rows:
        count = int(row['c'])
        status = row['status']
        direction = row['direction']
        result[direction] = result.get(direction, 0) + count
        result[status] = result.get(status, 0) + count
    return result


def delete_message(message_id):
    """删除单条消息，返回是否删除成功。"""
    try:
        with transaction() as conn:
            cur = conn.execute("DELETE FROM bot_messages WHERE id = ?", (message_id,))
            return cur.rowcount > 0
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'删除消息失败: {e}')
        return False


def clear_messages(direction=None):
    """清空消息（direction 为空表示全部），返回删除条数。"""
    try:
        with transaction() as conn:
            if direction in (DIR_OUT, DIR_IN):
                cur = conn.execute(
                    "DELETE FROM bot_messages WHERE direction = ?", (direction,))
            else:
                cur = conn.execute("DELETE FROM bot_messages")
            return cur.rowcount
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'清空消息失败: {e}')
        return 0


def _queue_limit():
    """读取队列上限配置（读取失败时退回 200）。"""
    try:
        from config import get_config_value
        return int(get_config_value('BOT_MESSAGE_QUEUE_LIMIT', 200) or 0)
    except Exception:
        return 200
