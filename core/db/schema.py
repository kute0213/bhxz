"""数据库 schema 初始化 —— 建表与默认数据。"""

import hashlib
import sys
import sqlite3
from datetime import datetime

from config import DB_PATH as _get_db_path
from core.db.connection import get_db
from core.system.logger import log


def init_db():
    """初始化数据库结构和默认数据。"""
    try:
        conn = get_db()
    except sqlite3.OperationalError as e:
        msg = str(e)
        if '锁定' in msg or 'locked' in msg.lower():
            print(f'[FATAL] 数据库被锁定: {msg}', file=sys.stderr)
            print('[提示] 请打开任务管理器，结束所有 python.exe 进程后重试。', file=sys.stderr)
        else:
            print(f'[FATAL] 数据库连接失败: {msg}', file=sys.stderr)
            print(f'[提示] 数据库路径: {_get_db_path}', file=sys.stderr)
            print('[提示] 切勿手动删除 site.db-wal / site.db-shm，里面可能还有未合并的已提交数据。', file=sys.stderr)
            print('[提示] 请先结束占用数据库的其他进程，WAL 会由 SQLite 自动恢复。', file=sys.stderr)
        sys.stderr.flush()
        raise
    except Exception as e:
        print(f'[FATAL] init_db: 获取数据库连接失败: {e}', file=sys.stderr)
        sys.stderr.flush()
        raise

    cursor = conn.cursor()

    # 仅 users 表使用自增主键（INTEGER PRIMARY KEY AUTOINCREMENT）；
    # 其余表主键一律为雪花 ID，由 core/shared/snowflake.next_id() 生成，
    # 插入时显式传值，故建表语句不带 AUTOINCREMENT（仅 INTEGER PRIMARY KEY）。
    tables = [
        ('users', '''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT DEFAULT '',
                avatar_key TEXT DEFAULT '',
                is_admin INTEGER DEFAULT 0,
                login_attempts INTEGER DEFAULT 0,
                locked_until TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                is_deleted INTEGER DEFAULT 0,
                deleted_at TEXT DEFAULT ''
            )
        '''),
        ('mod_intros', '''
            CREATE TABLE IF NOT EXISTS mod_intros (
                id INTEGER PRIMARY KEY,
                icon TEXT NOT NULL DEFAULT 'box',
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                link TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
        '''),
        # 数据库备份记录表
        ('db_backups', '''
            CREATE TABLE IF NOT EXISTS db_backups (
                id INTEGER PRIMARY KEY,
                backup_name TEXT NOT NULL,
                backup_path TEXT NOT NULL,
                backup_type TEXT NOT NULL DEFAULT 'scheduled',
                status TEXT NOT NULL DEFAULT 'running',
                size_bytes INTEGER DEFAULT 0,
                error_message TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                duration_seconds REAL DEFAULT 0
            )
        '''),
        # 系统设置表（用于管理后台在线编辑配置）
        ('settings', '''
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY,
                key TEXT UNIQUE NOT NULL,
                value TEXT DEFAULT '',
                description TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )
        '''),
        # 公开文件/目录映射表
        ('public_paths', '''
            CREATE TABLE IF NOT EXISTS public_paths (
                id INTEGER PRIMARY KEY,
                url_path TEXT UNIQUE NOT NULL,
                local_path TEXT NOT NULL,
                is_directory INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )
        '''),
        # 服务器指南表
        ('server_guides', '''
            CREATE TABLE IF NOT EXISTS server_guides (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                slug TEXT UNIQUE NOT NULL,
                summary TEXT DEFAULT '',
                content TEXT NOT NULL DEFAULT '',
                author_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                is_pinned INTEGER DEFAULT 0,
                sort_order INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT DEFAULT NULL,
                rejected_reason TEXT DEFAULT '',
                rejected_at TEXT DEFAULT NULL,
                replace_of INTEGER DEFAULT NULL
            )
        '''),
        # 指南编辑封禁表
        ('guide_edit_bans', '''
            CREATE TABLE IF NOT EXISTS guide_edit_bans (
                id INTEGER PRIMARY KEY,
                user_id INTEGER DEFAULT NULL,
                ip_address TEXT DEFAULT NULL,
                banned_by INTEGER NOT NULL,
                reason TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                expires_at TEXT DEFAULT NULL
            )
        '''),
        # IP 封禁已迁移至防火墙模块 —— 数据存储在 db/firewall.duckdb（firewall_bans 表）
        # 详见 services/firewall/service/database.py 与 services/firewall/service/core.py
        # 如需查询历史封禁数据，请使用 services.firewall 提供的公共 API
        # 广播邮件日志表
        ('broadcast_logs', '''
            CREATE TABLE IF NOT EXISTS broadcast_logs (
                id INTEGER PRIMARY KEY,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                sender_id INTEGER NOT NULL,
                sender_name TEXT NOT NULL,
                recipient_count INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        '''),
        # 大喇叭音频表（上传音频转码为 HLS，供游戏内大喇叭播放）
        # status: 0=私有 1=待审核 2=已公开（3=已驳回，仅遗留老数据保留，新驳回直接转为私有）
        ('music', '''
            CREATE TABLE IF NOT EXISTS music (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                username TEXT DEFAULT '',
                title TEXT NOT NULL,
                file_path TEXT DEFAULT '',
                status INTEGER DEFAULT 0,
                tags TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        '''),
        # 大喇叭音频收藏表（联合主键：同一用户对同一音频仅一条收藏记录）
        ('music_favorites', '''
            CREATE TABLE IF NOT EXISTS music_favorites (
                user_id INTEGER NOT NULL,
                music_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, music_id)
            )
        '''),
        # 背景图片表（status: 0=待审核 1=已通过 2=已驳回）
        ('backgrounds', '''
            CREATE TABLE IF NOT EXISTS backgrounds (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                status INTEGER DEFAULT 0,
                ratio REAL DEFAULT 1.7778,
                rejected_at TEXT DEFAULT NULL,
                created_at TEXT NOT NULL
            )
        '''),
        # 游戏账号注册申请表
        ('game_account_registrations', '''
            CREATE TABLE IF NOT EXISTS game_account_registrations (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                mc_username TEXT NOT NULL,
                encrypted_password TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reject_reason TEXT DEFAULT '',
                reviewed_by INTEGER DEFAULT NULL,
                reviewed_at TEXT DEFAULT NULL,
                created_at TEXT NOT NULL
            )
        '''),
        # 游戏账号封禁表
        ('game_account_bans', '''
            CREATE TABLE IF NOT EXISTS game_account_bans (
                id INTEGER PRIMARY KEY,
                mc_username TEXT NOT NULL UNIQUE,
                reason TEXT DEFAULT '',
                user_id INTEGER DEFAULT NULL,
                created_at TEXT NOT NULL,
                created_by INTEGER DEFAULT NULL
            )
        '''),
        # 游戏服务器封禁申请表（用户申请 → 管理员审批 → RCON ban → 到期自动 pardon）
        # status: pending=待审批 approved=已封禁 rejected=已驳回 expired=已到期自动解封
        ('game_server_ban_applications', '''
            CREATE TABLE IF NOT EXISTS game_server_ban_applications (
                id INTEGER PRIMARY KEY,
                applicant_id INTEGER NOT NULL,       -- 申请人（网站用户 ID）
                player_name TEXT NOT NULL,           -- 封禁玩家名（MC 游戏名）
                qq_name TEXT DEFAULT '',             -- 封禁玩家QQ名
                reason TEXT DEFAULT '',              -- 封禁理由
                status TEXT NOT NULL DEFAULT 'pending',
                reject_reason TEXT DEFAULT '',       -- 驳回原因
                reviewed_by INTEGER DEFAULT NULL,    -- 审批人（网站用户 ID）
                reviewed_at TEXT DEFAULT NULL,       -- 审批时间
                expires_at TEXT DEFAULT NULL,        -- 封禁到期时间（NULL = 永久）
                executed_at TEXT DEFAULT NULL,       -- RCON ban 执行时间
                pardoned_at TEXT DEFAULT NULL,       -- RCON pardon 执行时间
                created_at TEXT NOT NULL             -- 申请时间
            )
        '''),
        # 假人（BOT）申请表（用户申请 → 管理员审批 → RCON 生成 → 到期 RCON 杀死）
        # status: pending=待审核 approved=已生成 rejected=已驳回 killed=已下线
        ('bot_applications', '''
            CREATE TABLE IF NOT EXISTS bot_applications (
                id INTEGER PRIMARY KEY,
                applicant_id INTEGER NOT NULL,       -- 申请人（网站用户 ID）
                bot_name TEXT NOT NULL,              -- BOT 名称（MC 用户名）
                pos_x REAL NOT NULL DEFAULT 0,       -- 生成坐标 X
                pos_y REAL NOT NULL DEFAULT 0,       -- 生成坐标 Y
                pos_z REAL NOT NULL DEFAULT 0,       -- 生成坐标 Z
                offline_at TEXT NOT NULL,            -- 下线时间（到点执行杀死指令）
                status TEXT NOT NULL DEFAULT 'pending',
                reject_reason TEXT DEFAULT '',       -- 驳回原因
                reviewed_by INTEGER DEFAULT NULL,    -- 审批人（网站用户 ID）
                reviewed_at TEXT DEFAULT NULL,       -- 审批时间
                executed_at TEXT DEFAULT NULL,       -- RCON 生成执行时间
                killed_at TEXT DEFAULT NULL,         -- RCON 杀死执行时间
                last_error TEXT DEFAULT '',          -- 最近一次 RCON 执行错误
                created_at TEXT NOT NULL             -- 申请时间
            )
        '''),
        # 公共建筑表
        ('public_buildings', '''
            CREATE TABLE IF NOT EXISTS public_buildings (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                warp_name TEXT NOT NULL,
                description TEXT NOT NULL,
                usage_info TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                tags TEXT DEFAULT '',
                author_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                view_count INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT DEFAULT NULL,
                rejected_reason TEXT DEFAULT '',
                rejected_at TEXT DEFAULT NULL
            )
        '''),
        # 建筑评论表
        ('building_comments', '''
            CREATE TABLE IF NOT EXISTS building_comments (
                id INTEGER PRIMARY KEY,
                building_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        '''),
        # 建筑举报表
        ('building_reports', '''
            CREATE TABLE IF NOT EXISTS building_reports (
                id INTEGER PRIMARY KEY,
                building_id INTEGER NOT NULL,
                reporter_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                resolved_at TEXT DEFAULT NULL
            )
        '''),
        # 建筑收藏表（用户与建筑多对多，用于收藏功能与按收藏数排序）
        ('building_favorites', '''
            CREATE TABLE IF NOT EXISTS building_favorites (
                id INTEGER PRIMARY KEY,
                building_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(building_id, user_id)
            )
        '''),
        # 服务器指南收藏表（用户与指南多对多）
        ('guide_favorites', '''
            CREATE TABLE IF NOT EXISTS guide_favorites (
                id INTEGER PRIMARY KEY,
                guide_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(guide_id, user_id)
            )
        '''),
        # 失败邮件重试队列（发送失败的邮件落库，定时任务每 60 秒扫描重发）
        ('email_retry_queue', '''
            CREATE TABLE IF NOT EXISTS email_retry_queue (
                id INTEGER PRIMARY KEY,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                html TEXT NOT NULL DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                next_retry_at TEXT NOT NULL
            )
        '''),
        # 音频直播频道表
        # mode: 当前固定为 loop（循环播放音频）；字段保留用于兼容历史数据
        # status: live=直播中 stopped=已停止
        ('live_channels', '''
            CREATE TABLE IF NOT EXISTS live_channels (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                username TEXT DEFAULT '',
                title TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'loop',
                music_id INTEGER DEFAULT NULL,
                volume REAL NOT NULL DEFAULT 1.0,
                speed REAL NOT NULL DEFAULT 1.0,
                status TEXT NOT NULL DEFAULT 'live',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                stopped_at TEXT DEFAULT NULL,
                stop_reason TEXT DEFAULT ''
            )
        '''),
        # 音频直播封禁表（永久封禁，管理员可手动解封；每个用户最多一条）
        ('live_bans', '''
            CREATE TABLE IF NOT EXISTS live_bans (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                reason TEXT DEFAULT '',
                banned_by INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        '''),
        # 消息中心队列：官网 → 群机器人（out）与群机器人 → 官网（in）
        ('bot_messages', '''
            CREATE TABLE IF NOT EXISTS bot_messages (
                id INTEGER PRIMARY KEY,
                direction TEXT NOT NULL DEFAULT 'out',
                channel TEXT NOT NULL DEFAULT 'group',
                category TEXT NOT NULL DEFAULT 'notice',
                title TEXT DEFAULT '',
                content TEXT NOT NULL,
                payload TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                error TEXT DEFAULT '',
                sender TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        '''),
    ]

    for table_name, ddl in tables:
        try:
            cursor.execute(ddl)
        except Exception as e:
            log('ERROR', 'DB', f'创建表 {table_name} 时出错: {e}')

    conn.commit()

    # ---- 用户表软注销迁移 ----
    # 注销账号不再物理删除用户行（保留行与 ID，内容不删除、发布者显示为「账号已注销」），
    # 因此 username 不能再是全局唯一（多个已注销账号共用展示名）。
    # 唯一性改为「仅活跃账号唯一」：部分唯一索引 lower(username) WHERE is_deleted = 0。
    # 旧库的 users 表带内联 UNIQUE 约束，需重建表才能去掉（SQLite 无法直接删除约束）。
    try:
        user_cols = {row[1] for row in cursor.execute("PRAGMA table_info(users)").fetchall()}
        if user_cols and 'is_deleted' not in user_cols:
            log('INFO', 'DB', 'users 表缺少软注销字段，正在重建以移除 username 全局唯一约束')
            cursor.execute("ALTER TABLE users RENAME TO users_legacy")
            cursor.execute('''
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    email TEXT DEFAULT '',
                    avatar_key TEXT DEFAULT '',
                    is_admin INTEGER DEFAULT 0,
                    login_attempts INTEGER DEFAULT 0,
                    locked_until TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    is_deleted INTEGER DEFAULT 0,
                    deleted_at TEXT DEFAULT ''
                )
            ''')
            cursor.execute('''
                INSERT INTO users (id, username, password_hash, email, avatar_key,
                                   is_admin, login_attempts, locked_until, created_at)
                SELECT id, username, password_hash, email, avatar_key,
                       is_admin, login_attempts, locked_until, created_at
                FROM users_legacy
            ''')
            cursor.execute("DROP TABLE users_legacy")
            conn.commit()
            log('INFO', 'DB', 'users 表重建完成')
    except Exception as e:
        log('ERROR', 'DB', f'users 表软注销迁移失败: {e}')

    # 仅活跃账号的用户名唯一（已注销账号可共用「账号已注销」展示名）
    try:
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_active "
            "ON users (lower(username)) WHERE is_deleted = 0"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 users 活跃用户名唯一索引失败: {e}')

    # ---- 指南「替换草稿」字段迁移 ----
    # 修改已发布指南时不再原地改写，而是复制成新 ID 的草稿并记录 replace_of；
    # 审核通过后草稿接管原指南 ID。旧库需补列。
    try:
        guide_cols = {row[1] for row in cursor.execute("PRAGMA table_info(server_guides)").fetchall()}
        if guide_cols and 'replace_of' not in guide_cols:
            cursor.execute("ALTER TABLE server_guides ADD COLUMN replace_of INTEGER DEFAULT NULL")
            conn.commit()
            log('INFO', 'DB', 'server_guides 表已添加 replace_of 字段')
    except Exception as e:
        log('ERROR', 'DB', f'server_guides 表 replace_of 迁移失败: {e}')

    # ---- 索引 ----
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_server_guides_replace_of "
            "ON server_guides (replace_of)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 replace_of 索引失败: {e}')

    # 游戏服务器封禁申请：自动解封查询索引（status + expires_at，避免全表扫描）
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_game_ban_expiry "
            "ON game_server_ban_applications (status, expires_at)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 game_server_ban_applications 索引失败: {e}')

    # 假人申请：到期下线查询索引（status + offline_at，避免全表扫描）
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bot_offline "
            "ON bot_applications (status, offline_at)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 bot_applications 索引失败: {e}')

    # 公共建筑：收藏表索引（按建筑/用户统计收藏数）
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_building_fav_building "
            "ON building_favorites (building_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_building_fav_user "
            "ON building_favorites (user_id)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 building_favorites 索引失败: {e}')
    # 服务器指南：收藏表索引（按指南/用户统计收藏数）
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_guide_fav_guide "
            "ON guide_favorites (guide_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_guide_fav_user "
            "ON guide_favorites (user_id)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 guide_favorites 索引失败: {e}')

    # 音频直播：按用户/状态查询（单用户单直播校验、直播间列表）
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_live_channels_user_status "
            "ON live_channels (user_id, status)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_live_channels_status "
            "ON live_channels (status)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 live_channels 索引失败: {e}')

    # 消息中心：按「方向 + 状态」拉取待发送消息
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bot_messages_pull "
            "ON bot_messages (direction, status, id)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 bot_messages 索引失败: {e}')

    # 失败邮件重试队列：按「状态 + 下次重试时间」扫描到期邮件
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_email_retry_due "
            "ON email_retry_queue (status, next_retry_at)"
        )
    except Exception as e:
        log('ERROR', 'DB', f'创建 email_retry_queue 索引失败: {e}')

    # ---- 管理员账号 ----
    # 确保 PRIMARY_ADMIN_USERNAMES 中的所有账号为管理员，
    # 但不会移除其他用户的管理员权限。
    from config import PRIMARY_ADMIN_USERNAMES
    for admin_username in PRIMARY_ADMIN_USERNAMES:
        cursor.execute(
            "SELECT id FROM users WHERE lower(username) = lower(?) LIMIT 1",
            (admin_username,),
        )
        row = cursor.fetchone()
        if row:
            cursor.execute(
                "UPDATE users SET is_admin = 1 WHERE id = ?",
                (row[0],),
            )
        else:
            # 用户不存在时不自动创建（避免意外创建账号）
            log('INFO', 'DB', f'管理员账号 {admin_username} 尚未注册，跳过')

    # 检查是否至少有一个管理员，若没有任何管理员则创建默认 admin 账号
    cursor.execute("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")
    admin_count = cursor.fetchone()[0]
    if admin_count == 0:
        cursor.execute(
            "INSERT OR IGNORE INTO users (username, password_hash, is_admin, created_at) VALUES (?, ?, ?, ?)",
            ('admin', hashlib.sha256('admin1324'.encode('utf-8')).hexdigest(), 1, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        )
        conn.commit()

    # ---- 默认模组介绍（仅在表为空时批量插入，使用 INSERT OR IGNORE） ----
    cursor.execute("SELECT COUNT(*) AS c FROM mod_intros")
    count_row = cursor.fetchone()
    if count_row and count_row[0] == 0:
        default_intros = [
            ('mountain-snow', 'Terralith', '塑造出峡谷、高山等千变万化的地形，等你去揭开每一处的神秘面纱。'),
            ('snowflake', 'SnowySpirit', '让世界被冰雪覆盖，可在冰雪城堡聚会，或在冰湖享受垂钓时光。'),
            ('building-2', 'Towns', '助力搭建宏伟城镇与高耸塔楼，见证文明从萌芽走向繁盛。'),
            ('sofa', 'Macaw 家具', '提供海量精致家具，无论是打造温馨小窝还是豪华宫殿，都能轻松实现。'),
            ('chef-hat', 'FarmersDelight', '体验耕耘收获，烹饪出美味食物，享受田园慢生活。'),
            ('grape', 'letsdo-viney', '种植葡萄酿造美酒，体验田园雅趣，一瓶顶级美酒，需要现实时间的数月哦！'),
            ('store', 'TradingPost', '无需频繁点击村民进行交易，可以直接通过交易站和附近村民交易。'),
            ('circle-dot', 'Waystones', '自由设置传送点，快速穿梭各地，冒险更高效。'),
            ('pickaxe', 'VeinMining', '挖矿砍树连贯进行，战斗时享受超强属性带来的爽感。'),
            ('car', 'Automobility', '亲手打造独特座驾，在赛道上和好友激情飙车。'),
            ('camera', 'Exposure', '记录方块世界美景，制作相册分享精彩。'),
            ('backpack', 'TravelersBackpack', '大容量背包，收纳方便，冒险轻装上阵。'),
        ]
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        from core.shared.snowflake import next_id
        for icon, title, content in default_intros:
            cursor.execute(
                "INSERT OR IGNORE INTO mod_intros (id, icon, title, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (next_id(), icon, title, content, now)
            )
        conn.commit()

    conn.close()
