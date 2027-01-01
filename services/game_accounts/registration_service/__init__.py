"""游戏账号注册申请数据库操作 —— 申请、审批、封禁。

审批通过后通过 RCON 执行 /easywhitelist add 命令将玩家添加到白名单。
"""

from datetime import datetime
from typing import List, Optional, Tuple

from core.db import get_db
from core.shared.snowflake import next_id

# 列表分页大小：每次加载 10 条，前端点击「加载更多」再取下一页
PAGE_SIZE = 5


# ---------------------------------------------------------------------------
# 注册申请
# ---------------------------------------------------------------------------

def create_application(user_id: int, mc_username: str) -> Tuple[bool, str]:
    """创建游戏账号注册申请。

    Args:
        user_id: 网站用户 ID
        mc_username: 申请的 MC 用户名

    Returns:
        (success, message)
    """
    from core.shared.validation import validate_mc_username

    mc_username = mc_username.strip()
    valid_mc, mc_err = validate_mc_username(mc_username)
    if not valid_mc:
        return False, mc_err

    conn = get_db()
    app_id = next_id()
    applicant_name = ''
    try:
        # 检查是否已被封禁（按用户名或用户ID）
        banned = conn.execute(
            "SELECT id FROM game_account_bans WHERE mc_username = ? OR user_id = ?",
            (mc_username, user_id),
        ).fetchone()
        if banned:
            return False, '你的账号已被禁止申请注册'

        # 检查是否有待处理的申请
        existing = conn.execute(
            "SELECT id FROM game_account_registrations WHERE mc_username = ? AND status = 'pending'",
            (mc_username,),
        ).fetchone()
        if existing:
            return False, '该账号已有待处理的注册申请'

        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute(
            """INSERT INTO game_account_registrations
               (id, user_id, mc_username, encrypted_password, status, created_at)
               VALUES (?, ?, ?, '', 'pending', ?)""",
            (app_id, user_id, mc_username, now),
        )
        conn.commit()
        row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        applicant_name = row['username'] if row else ''
    except Exception as e:
        return False, f'提交申请失败: {e}'
    finally:
        conn.close()

    # 通知管理员（邮件 + 群消息，各自独立开关，失败不影响主流程）
    try:
        from services.mail import notify_admins_pending, review_pending as build_pending_html
        notify_admins_pending(
            'pending_game_account',
            f'[账号审核] {applicant_name or user_id} 申请游戏账号「{mc_username}」',
            f'管理员您好，\n\n用户 {applicant_name or user_id} 提交了游戏账号注册申请「{mc_username}」。\n'
            f'请尽快前往管理后台审核。\n',
            build_pending_html(mc_username, applicant_name or str(user_id), '一个游戏账号注册申请'),
        )
    except Exception:
        pass
    try:
        from services.message_hub import notify_pending
        notify_pending('pending_game_account', mc_username,
                       applicant_name or str(user_id), action='申请', item_id=app_id)
    except Exception:
        pass

    return True, '注册申请已提交，等待管理员审核'


def get_pending_applications() -> List[dict]:
    """获取所有待审批的注册申请。"""
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT r.id, r.user_id, r.mc_username, r.created_at, u.username AS applicant
               FROM game_account_registrations r
               JOIN users u ON r.user_id = u.id
               WHERE r.status = 'pending'
               ORDER BY r.created_at DESC""",
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_all_applications() -> List[dict]:
    """获取所有注册申请记录（含已处理）。"""
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT r.id, r.user_id, r.mc_username, r.status,
                      r.created_at, r.reviewed_at, r.reject_reason,
                      u.username AS applicant, ru.username AS reviewer
               FROM game_account_registrations r
               JOIN users u ON r.user_id = u.id
               LEFT JOIN users ru ON r.reviewed_by = ru.id
               ORDER BY r.created_at DESC""",
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_applications_page(status=None, page=1, page_size=PAGE_SIZE) -> Tuple[List[dict], int]:
    """分页获取注册申请记录（可选按状态筛选）。

    Args:
        status: None 或 'all' 表示全部；否则为 'pending'/'approved'/'rejected'。
        page: 页码，从 1 开始。

    Returns:
        (items, total)
    """
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or PAGE_SIZE), 50))
    where = ''
    params: Tuple = ()
    if status and status != 'all':
        where = ' WHERE r.status = ?'
        params = (status,)

    conn = get_db()
    try:
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM game_account_registrations r{where}",
            params,
        ).fetchone()['c']
        rows = conn.execute(
            f"""SELECT r.id, r.user_id, r.mc_username, r.status,
                       r.created_at, r.reviewed_at, r.reject_reason,
                       u.username AS applicant, ru.username AS reviewer
               FROM game_account_registrations r
               JOIN users u ON r.user_id = u.id
               LEFT JOIN users ru ON r.reviewed_by = ru.id
               {where}
               ORDER BY r.created_at DESC
               LIMIT ? OFFSET ?""",
            (*params, page_size, (page - 1) * page_size),
        ).fetchall()
        return [dict(r) for r in rows], total
    finally:
        conn.close()


def get_application_by_id(app_id: int) -> Optional[dict]:
    """获取单个申请详情。"""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM game_account_registrations WHERE id = ?",
            (app_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def approve_application(app_id: int, reviewer_id: int) -> Tuple[bool, str]:
    """审批通过注册申请，执行 RCON 白名单添加。

    通过 RCON 发送 /easywhitelist add 命令将玩家添加到白名单。

    Returns:
        (success, message)
    """
    app = get_application_by_id(app_id)
    if not app:
        return False, '申请不存在'
    if app['status'] != 'pending':
        return False, '该申请已处理'

    from services.rcon.easy_auth import whitelist_add_player

    # 执行 RCON 白名单添加
    succ, msg = whitelist_add_player(app['mc_username'])
    if not succ:
        return False, f'白名单添加失败: {msg}'

    # 更新数据库状态
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_db()
    try:
        conn.execute(
            """UPDATE game_account_registrations
               SET status = 'approved', reviewed_by = ?, reviewed_at = ?, encrypted_password = ''
               WHERE id = ?""",
            (reviewer_id, now, app_id),
        )
        conn.commit()
        return True, f'已批准并添加 {app["mc_username"]} 到白名单'
    except Exception as e:
        return False, f'更新数据库失败: {e}'
    finally:
        conn.close()


def reject_application(app_id: int, reviewer_id: int, reason: str = '') -> Tuple[bool, str]:
    """驳回注册申请。"""
    app = get_application_by_id(app_id)
    if not app:
        return False, '申请不存在'
    if app['status'] != 'pending':
        return False, '该申请已处理'

    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_db()
    try:
        conn.execute(
            """UPDATE game_account_registrations
               SET status = 'rejected', reviewed_by = ?, reviewed_at = ?,
                   reject_reason = ?, encrypted_password = ''
               WHERE id = ?""",
            (reviewer_id, now, reason, app_id),
        )
        conn.commit()
        return True, '已驳回申请'
    except Exception as e:
        return False, f'操作失败: {e}'
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 封禁管理
# ---------------------------------------------------------------------------

def ban_account(mc_username: str, reason: str, created_by: int) -> Tuple[bool, str]:
    """禁止某个 MC 用户名申请注册。"""
    mc_username = mc_username.strip()
    if not mc_username:
        return False, 'MC 用户名不能为空'

    conn = get_db()
    try:
        existing = conn.execute(
            "SELECT id, user_id FROM game_account_bans WHERE mc_username = ?",
            (mc_username,),
        ).fetchone()
        if existing:
            return False, '该账号已被封禁'

        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute(
            "INSERT INTO game_account_bans (id, mc_username, reason, created_at, created_by, user_id) VALUES (?, ?, ?, ?, ?, NULL)",
            (next_id(), mc_username, reason, now, created_by),
        )
        conn.commit()

        return True, f'已封禁账号 {mc_username}'
    except Exception as e:
        return False, f'封禁失败: {e}'
    finally:
        conn.close()


def unban_account(mc_username: str) -> Tuple[bool, str]:
    """解除封禁。"""
    conn = get_db()
    try:
        conn.execute(
            "DELETE FROM game_account_bans WHERE mc_username = ?",
            (mc_username,),
        )
        conn.commit()
        return True, f'已解除封禁 {mc_username}'
    except Exception as e:
        return False, f'解封失败: {e}'
    finally:
        conn.close()


def get_banned_accounts() -> List[dict]:
    """获取所有被封禁的账号。"""
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT b.id, b.mc_username, b.reason, b.created_at, b.user_id, u.username AS created_by_name
               FROM game_account_bans b
               LEFT JOIN users u ON b.created_by = u.id
               ORDER BY b.created_at DESC""",
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def is_banned(mc_username: str, user_id: int = None) -> bool:
    """检查 MC 用户名或用户 ID 是否被封禁。"""
    conn = get_db()
    try:
        if user_id is not None:
            row = conn.execute(
                "SELECT id FROM game_account_bans WHERE mc_username = ? OR user_id = ?",
                (mc_username, user_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM game_account_bans WHERE mc_username = ?",
                (mc_username,),
            ).fetchone()
        return row is not None
    finally:
        conn.close()