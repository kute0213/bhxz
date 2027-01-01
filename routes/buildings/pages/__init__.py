"""公共建筑公开页面：列表、新建、详情。"""

from datetime import datetime

from flask import abort, request, url_for, flash, jsonify

from core.auth import get_current_user, login_required
from core.db import get_db, transaction
from core.shared.snowflake import next_id
from core.helpers import render_page
from core.shared.captcha import captcha_service
from core.shared.ip import get_client_ip
from routes.buildings import buildings_bp
from routes.community.helpers import _respond, _is_ajax
from services import buildings as buildings_service
from services.mail import notify_admins_pending, review_pending as build_pending_html


def _notify_admins_new_building(title, author_name, item_id=None):
    """通知所有管理员有新公共建筑待审核（邮件 + Bot 群消息，互不影响）。"""
    subject = f'[建筑审核] {author_name} 发布了「{title}」'
    body = (
        f'管理员您好，\n\n'
        f'用户 {author_name} 提交了一个公共建筑「{title}」。\n'
        f'请尽快前往管理后台审核。\n'
    )
    html = build_pending_html(title, author_name, '一个公共建筑')
    notify_admins_pending('pending_building', subject, body, html)

    from services.message_hub import notify_pending
    notify_pending('pending_building', title, author_name,
                   action='提交', item_id=item_id)


def _render_building_page(my_mode=False, fav_mode=False):
    """渲染公共建筑列表页。

    my_mode=True 展示当前用户的全部建筑（含待审核 / 未通过），
    fav_mode=True 展示当前用户收藏的建筑；
    二者均为独立页面，公开列表不再通过 ?my=1 / ?fav=1 切换。
    页面仅渲染骨架，列表数据由前端按页面类型调用对应 API 获取。
    """
    query = (request.args.get('q') or '').strip()
    active_tag = (request.args.get('tag') or '').strip()

    return render_page(
        'buildings/index.html',
        my_mode=my_mode,
        fav_mode=fav_mode,
        search_query=query,
        active_tag=active_tag,
        all_tags=buildings_service.get_all_tags(),
    )


@buildings_bp.route('/buildings')
def building_list():
    """公共建筑公开列表（支持 ?q=关键词、?tag=标签）。"""
    return _render_building_page()


@buildings_bp.route('/buildings/my')
@login_required
def building_list_my():
    """我的建筑（独立页面，展示本人发布的全部状态建筑）。"""
    return _render_building_page(my_mode=True)


@buildings_bp.route('/buildings/favorites')
@login_required
def building_list_favorites():
    """我的收藏（独立页面，按收藏时间倒序）。"""
    return _render_building_page(fav_mode=True)


@buildings_bp.route('/buildings/create', methods=['GET', 'POST'])
@login_required
def building_create():
    """成员发布新公共建筑（需要审核）。"""
    user = get_current_user()

    if request.method == 'POST':
        # 错误统一响应：AJAX 返回 JSON，普通表单 flash + 重新渲染
        def fail(msg):
            if _is_ajax():
                return jsonify({'success': False, 'message': msg})
            flash(msg, 'error')
            return render_page('buildings/create.html', building=None)

        # 检查待审核数量上限（总量 + 公共建筑单类）
        from services.content_limits import check_pending_limit
        allowed, msg = check_pending_limit(user, 'building')
        if not allowed:
            return fail(msg)

        title = (request.form.get('title') or '').strip()
        warp_name = (request.form.get('warp_name') or '').strip()
        description = (request.form.get('description') or '').strip()
        usage_info = (request.form.get('usage_info') or '').strip()
        notes = (request.form.get('notes') or '').strip()
        tags = buildings_service.normalize_tags(request.form.get('tags'))

        if not title or not warp_name or not description:
            return fail('标题、领地名和介绍不能为空')

        # 内容注入检测
        from services.firewall.protection.content_filter import check_content_injection
        inj_result = check_content_injection(
            user_id=user['id'],
            content=f'{title}\n{warp_name}\n{description}\n{usage_info}\n{notes}\n{tags}',
            content_type='building',
            ip_address=get_client_ip(),
            username=user['username'],
        )
        if inj_result['blocked']:
            return fail(inj_result['message'])

        # 验证图形验证码
        captcha_input = (request.form.get('captcha') or '').strip()
        captcha_id = (request.form.get('captcha_id') or '').strip()
        if not captcha_service.verify(captcha_id, captcha_input):
            return fail('验证码错误或已过期')

        conn = get_db()
        try:
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            building_id = next_id()
            conn.execute(
                """
                INSERT INTO public_buildings
                (id, title, warp_name, description, usage_info, notes, tags, author_id,
                 status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (building_id, title, warp_name, description, usage_info, notes, tags,
                 user['id'], now, now),
            )
            conn.commit()
            _notify_admins_new_building(title, user['username'], item_id=building_id)
            return _respond('公共建筑已提交，等待管理员审核', 'success',
                            redirect_to=url_for('buildings.building_list_my'))
        except Exception as e:
            conn.rollback()
            return fail(f'提交失败: {e}')
        finally:
            conn.close()

    return render_page('buildings/create.html', building=None)


@buildings_bp.route('/buildings/<int:building_id>')
def building_detail(building_id):
    """公共建筑详情页（公开；作者可在我的建筑中查看）。"""
    user = get_current_user()
    conn = get_db()
    author_reported = False
    try:
        row = conn.execute(
            """
            SELECT b.*, u.username as author_name
            FROM public_buildings b
            LEFT JOIN users u ON b.author_id = u.id
            WHERE b.id = ?
            """,
            (building_id,),
        ).fetchone()

        if not row:
            abort(404)

        building = dict(row)

        # 非审核通过且非作者本人，禁止查看
        if building['status'] != 'approved' and (not user or building['author_id'] != user['id']):
            abort(404)

        # 收藏数
        fav = conn.execute(
            "SELECT COUNT(*) AS c FROM building_favorites WHERE building_id = ?",
            (building_id,),
        ).fetchone()
        building['favorite_count'] = fav['c'] if fav else 0

        # 当前用户是否已收藏
        building['is_favorited'] = False
        if user:
            r = conn.execute(
                "SELECT 1 FROM building_favorites WHERE building_id = ? AND user_id = ? LIMIT 1",
                (building_id, user['id']),
            ).fetchone()
            building['is_favorited'] = r is not None

        # 检查当前用户是否已举报过此建筑
        if user:
            r = conn.execute(
                "SELECT 1 FROM building_reports WHERE building_id = ? AND reporter_id = ? LIMIT 1",
                (building_id, user['id']),
            ).fetchone()
            author_reported = r is not None

        # 统计评论数（评论列表由前端调用 /api/buildings/<id>/comments 分段加载）
        c = conn.execute(
            "SELECT COUNT(*) AS c FROM building_comments WHERE building_id = ?",
            (building_id,),
        ).fetchone()
        building['comment_count'] = c['c'] if c else 0

    finally:
        conn.close()

    # 增加浏览次数：任何访问都计数（含作者本人与管理员的查看）
    # transaction() 退出时自动 commit，避免计数丢失；失败时记录日志而非静默吞掉
    try:
        with transaction() as conn:
            conn.execute(
                "UPDATE public_buildings SET view_count = view_count + 1 WHERE id = ?",
                (building_id,),
            )
        building['view_count'] = (building.get('view_count') or 0) + 1
    except Exception as e:
        from core.system.logger import log_module, register_module_log
        register_module_log('buildings')
        log_module('buildings', 'WARNING', 'Buildings', f'建筑浏览次数更新失败 id={building_id}: {e}')

    return render_page(
        'buildings/detail.html',
        building=building,
        author_reported=author_reported,
    )
