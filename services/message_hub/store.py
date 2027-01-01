"""消息中心存储层 —— 独立的 DuckDB 数据库（bot_messages 表）。

数据库文件：``uploads/db/message_hub.duckdb``，与主站 SQLite、防火墙 DuckDB、
访问日志 DuckDB 完全隔离；消息过期后由「自动维护」定时清理。

字段约定：
    direction  out（官网 → 群）/ in（群 → 官网）
    status     pending（待发送）/ sent（已发送）/ received（已接收）/ failed（发送失败）
    category   pending_guide / pending_music / pending_building / pending_background / test / notice

并发说明：DuckDB 单文件建议单连接，这里所有读写共用一条连接并用可重入锁串行化。
"""

import os
import threading
from datetime import datetime, timedelta

from config import APP_ROOT
from core.shared.snowflake import next_id
from core.system.logger import log_module, register_module_log

register_module_log('message_hub')

DB_DIR = os.path.join(APP_ROOT, 'uploads', 'db')
DB_PATH = os.path.join(DB_DIR, 'message_hub.duckdb')

# 方向
DIR_OUT = 'out'
DIR_IN = 'in'
# 状态
STATUS_PENDING = 'pending'
STATUS_SENT = 'sent'
STATUS_RECEIVED = 'received'
STATUS_FAILED = 'failed'

_COLUMNS = (
    'id', 'direction', 'channel', 'category', 'title', 'content', 'payload',
    'status', 'error', 'sender', 'created_at', 'updated_at',
)

_CREATE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS bot_messages (
        id BIGINT PRIMARY KEY,
        direction VARCHAR NOT NULL DEFAULT 'out',
        channel VARCHAR NOT NULL DEFAULT 'group',
        category VARCHAR NOT NULL DEFAULT 'notice',
        title VARCHAR DEFAULT '',
        content VARCHAR NOT NULL,
        payload VARCHAR DEFAULT '',
        status VARCHAR NOT NULL DEFAULT 'pending',
        error VARCHAR DEFAULT '',
        sender VARCHAR DEFAULT '',
        created_at TIMESTAMP NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_bot_messages_pull "
    "ON bot_messages(direction, status, id)",
    "CREATE INDEX IF NOT EXISTS idx_bot_messages_created "
    "ON bot_messages(created_at)",
)

_conn = None
_conn_lock = threading.RLock()


def _now():
    return datetime.now()


def _fmt(value):
    """把 TIMESTAMP 字段格式化为统一文本。"""
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S')
    return str(value)


def _row_to_dict(row):
    """按 _COLUMNS 把元组行转成字典（时间字段格式化）。"""
    data = dict(zip(_COLUMNS, row))
    data['created_at'] = _fmt(data.get('created_at'))
    data['updated_at'] = _fmt(data.get('updated_at'))
    return data


# ---------------------------------------------------------------------------
# 连接与初始化
# ---------------------------------------------------------------------------
def _get_conn():
    """懒加载 DuckDB 连接（首次调用时建表并尝试迁移旧 SQLite 数据）。"""
    global _conn
    with _conn_lock:
        if _conn is not None:
            return _conn
        import duckdb
        os.makedirs(DB_DIR, exist_ok=True)
        conn = duckdb.connect(DB_PATH)
        conn.execute("SET threads TO 2")
        conn.execute("SET memory_limit = '256MB'")
        for statement in _CREATE_STATEMENTS:
            conn.execute(statement)
        _conn = conn
        # 迁移在锁内完成，避免其他线程读到迁移中的半成品数据
        _migrate_from_sqlite(conn)
        return conn


def _migrate_from_sqlite(conn):
    """把早期版本写在主站 SQLite 里的 bot_messages 迁移过来（仅执行一次）。

    迁移成功后删除 SQLite 旧表，避免每次启动重复导入；任何异常都静默忽略，
    绝不因为迁移影响正常写入。
    """
    try:
        if conn.execute("SELECT COUNT(*) FROM bot_messages").fetchone()[0]:
            return
        from core.db import get_db
        conn_sqlite = get_db()
        try:
            exists = conn_sqlite.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='bot_messages'"
            ).fetchone()
            if not exists:
                return
            rows = conn_sqlite.execute(
                "SELECT id, direction, channel, category, title, content, payload, "
                "status, error, sender, created_at, updated_at FROM bot_messages"
            ).fetchall()
        finally:
            conn_sqlite.close()

        if not rows:
            return
        payload = [
            (
                row['id'], row['direction'], row['channel'], row['category'],
                row['title'] or '', row['content'], row['payload'] or '',
                row['status'], row['error'] or '', row['sender'] or '',
                datetime.strptime(row['created_at'], '%Y-%m-%d %H:%M:%S'),
                datetime.strptime(row['updated_at'], '%Y-%m-%d %H:%M:%S'),
            )
            for row in rows
        ]
        conn.executemany(
            "INSERT INTO bot_messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            payload,
        )
        log_module('message_hub', 'INFO', 'MessageStore',
                   f'已从 SQLite 迁移 {len(payload)} 条消息到独立 DuckDB 库')

        # 迁移成功后再删除旧表，失败时保留以便下次重试
        try:
            from core.db import transaction
            with transaction() as sqlite_conn:
                sqlite_conn.execute("DROP TABLE bot_messages")
        except Exception:
            pass
    except Exception as e:
        log_module('message_hub', 'WARNING', 'MessageStore', f'迁移旧消息失败: {e}')


# ---------------------------------------------------------------------------
# 写入
# ---------------------------------------------------------------------------
def enqueue(content, title='', category='notice', channel='group', payload=''):
    """把一条「官网 → 群」的消息写入待发送队列，返回消息 ID（失败返回 0）。"""
    content = (content or '').strip()
    if not content:
        return 0
    message_id = next_id()
    now = _now()
    limit = _queue_limit()
    try:
        with _conn_lock:
            conn = _get_conn()
            conn.execute(
                "INSERT INTO bot_messages VALUES (?, 'out', ?, ?, ?, ?, ?, "
                "'pending', '', '', ?, ?)",
                (message_id, channel, category, title, content, payload, now, now),
            )
            if limit > 0:
                total = conn.execute(
                    "SELECT COUNT(*) FROM bot_messages "
                    "WHERE direction = 'out' AND status = 'pending'"
                ).fetchone()[0]
                excess = int(total) - limit
                if excess > 0:
                    conn.execute(
                        "DELETE FROM bot_messages WHERE id IN ("
                        "  SELECT id FROM bot_messages "
                        "  WHERE direction = 'out' AND status = 'pending' "
                        "  ORDER BY id ASC LIMIT ?)",
                        (excess,),
                    )
        log_module('message_hub', 'INFO', 'MessageStore',
                   f'入队消息 {message_id}（{category}）')
        return message_id
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'入队消息失败: {e}')
        return 0


def record_incoming(content, sender='', channel='group', category='notice',
                    title='', payload=''):
    """记录一条「群 → 官网」的入站消息（当前仅落库展示，用于后续扩展）。"""
    content = (content or '').strip()
    if not content:
        return 0
    message_id = next_id()
    now = _now()
    try:
        with _conn_lock:
            _get_conn().execute(
                "INSERT INTO bot_messages VALUES (?, 'in', ?, ?, ?, ?, ?, "
                "'received', '', ?, ?, ?)",
                (message_id, channel, category, title, content, payload,
                 sender, now, now),
            )
        return message_id
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'记录入站消息失败: {e}')
        return 0


def pull_pending(limit=20):
    """取出最多 limit 条待发送消息并标记为已发送，返回消息列表。"""
    limit = max(1, min(int(limit or 20), 100))
    now = _now()
    try:
        with _conn_lock:
            conn = _get_conn()
            rows = conn.execute(
                "SELECT id, direction, channel, category, title, content, payload, "
                "status, error, sender, created_at, updated_at "
                "FROM bot_messages WHERE direction = 'out' AND status = 'pending' "
                "ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
            if not rows:
                return []
            ids = [row[0] for row in rows]
            for message_id in ids:
                conn.execute(
                    "UPDATE bot_messages SET status = 'sent', updated_at = ? WHERE id = ?",
                    (now, message_id),
                )
        return [_row_to_dict(row) for row in rows]
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'拉取待发送消息失败: {e}')
        return []


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------
def list_messages(direction=None, limit=50, offset=0):
    """分页列出消息（direction 为空表示全部），按 ID 倒序。"""
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    sql = ("SELECT id, direction, channel, category, title, content, payload, "
           "status, error, sender, created_at, updated_at FROM bot_messages")
    params = []
    if direction in (DIR_OUT, DIR_IN):
        sql += " WHERE direction = ?"
        params.append(direction)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    try:
        with _conn_lock:
            rows = _get_conn().execute(sql, params).fetchall()
        return [_row_to_dict(row) for row in rows]
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'读取消息列表失败: {e}')
        return []


def count_messages(direction=None):
    """统计消息条数（direction 为空表示全部）。"""
    try:
        with _conn_lock:
            conn = _get_conn()
            if direction in (DIR_OUT, DIR_IN):
                row = conn.execute(
                    "SELECT COUNT(*) FROM bot_messages WHERE direction = ?",
                    (direction,),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) FROM bot_messages").fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return 0


def stats():
    """返回消息中心概览：待发送 / 已发送 / 已接收 / 方向总数。"""
    result = {'pending': 0, 'sent': 0, 'received': 0, 'failed': 0, 'in': 0, 'out': 0}
    try:
        with _conn_lock:
            rows = _get_conn().execute(
                "SELECT direction, status, COUNT(*) FROM bot_messages "
                "GROUP BY direction, status"
            ).fetchall()
    except Exception:
        return result
    for direction, status, count in rows:
        count = int(count)
        result[direction] = result.get(direction, 0) + count
        result[status] = result.get(status, 0) + count
    return result


# ---------------------------------------------------------------------------
# 删除与清理
# ---------------------------------------------------------------------------
def mark_resolved(message_id):
    """把一条待审核通知标记为已处理（同意 / 驳回后调用）。"""
    try:
        with _conn_lock:
            _get_conn().execute(
                "UPDATE bot_messages SET status = 'resolved', updated_at = ? WHERE id = ?",
                (_now(), message_id),
            )
        return True
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'标记消息已处理失败: {e}')
        return False


def delete_message(message_id):
    """删除单条消息，返回是否删除成功。"""
    try:
        with _conn_lock:
            conn = _get_conn()
            exists = conn.execute(
                "SELECT COUNT(*) FROM bot_messages WHERE id = ?", (message_id,)
            ).fetchone()[0]
            if not exists:
                return False
            conn.execute("DELETE FROM bot_messages WHERE id = ?", (message_id,))
        return True
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'删除消息失败: {e}')
        return False


def clear_messages(direction=None):
    """清空消息（direction 为空表示全部），返回删除条数。"""
    try:
        with _conn_lock:
            conn = _get_conn()
            if direction in (DIR_OUT, DIR_IN):
                row = conn.execute(
                    "SELECT COUNT(*) FROM bot_messages WHERE direction = ?",
                    (direction,),
                ).fetchone()
                conn.execute("DELETE FROM bot_messages WHERE direction = ?", (direction,))
            else:
                row = conn.execute("SELECT COUNT(*) FROM bot_messages").fetchone()
                conn.execute("DELETE FROM bot_messages")
        return int(row[0]) if row else 0
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'清空消息失败: {e}')
        return 0


def cleanup_expired(days):
    """删除超过保留天数的消息，返回删除条数（days <= 0 表示不清理）。"""
    try:
        days = int(days)
    except (TypeError, ValueError):
        return 0
    if days <= 0:
        return 0
    cutoff = datetime.now() - timedelta(days=days)
    try:
        with _conn_lock:
            conn = _get_conn()
            row = conn.execute(
                "SELECT COUNT(*) FROM bot_messages WHERE created_at < ?", (cutoff,)
            ).fetchone()
            count = int(row[0]) if row else 0
            if count:
                conn.execute("DELETE FROM bot_messages WHERE created_at < ?", (cutoff,))
        if count:
            log_module('message_hub', 'INFO', 'MessageStore',
                       f'清理过期消息 {count} 条（保留 {days} 天）')
        return count
    except Exception as e:
        log_module('message_hub', 'ERROR', 'MessageStore', f'清理过期消息失败: {e}')
        return 0


def _queue_limit():
    """读取队列上限配置（读取失败时退回 200）。"""
    try:
        from config import get_config_value
        return int(get_config_value('BOT_MESSAGE_QUEUE_LIMIT', 200) or 0)
    except Exception:
        return 200
