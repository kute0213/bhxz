"""大喇叭音频业务服务 - 上传转码 HLS。

上传采用「异步任务 + 轮询进度」：
- 每次上传创建独立临时目录（.tmp_<uuid>）与独立 ffmpeg 子进程，多用户并发互不冲突
- 后台线程运行 ffmpeg 并解析 -progress 输出，转码百分比通过 get_upload_progress 获取
"""

import errno
import os
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime

from core.db import get_db, transaction
from core.shared.snowflake import next_id
from config import (
    UPLOAD_MUSIC_DIR,
    MUSIC_ALLOWED_EXTENSIONS,
    FFMPEG_BIN,
    FFPROBE_BIN,
    FFMPEG_THREADS,
    AUDIO_MAX_BYTES,
)
from core.system.logger import log_module, register_module_log
from core.shared.process_utils import decode_output, popen_kwargs
from services.music.constants import (
    HLS_SEGMENT_SECONDS,
    STATUS_PENDING,
    STATUS_PRIVATE,
    UPLOAD_TASK_TTL,
)
from services.music.queries import parse_tags, _music_dir

register_module_log('music')


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


# ffmpeg 缺失时的统一提示（Windows 放 uploads/ffmpeg/，Linux/macOS 用系统 ffmpeg）
FFMPEG_MISSING_MSG = (
    '未找到 ffmpeg 可执行文件，无法转码：'
    'Windows 请将 ffmpeg.exe / ffprobe.exe 放到 uploads/ffmpeg/ 目录；'
    'Linux/macOS 请安装系统 ffmpeg'
)

# 重试后仍被占用时的统一提示（多为杀毒软件 / 播放器正在读取刚生成的文件）
FILE_BUSY_MSG = '音频文件被其他程序占用，暂时无法完成转码，请关闭正在使用该文件的程序后重试'


def _bin_missing(bin_path):
    """判断 ffmpeg / ffprobe 可执行文件是否不可用（内置路径不存在且 PATH 中也找不到）。"""
    return not (os.path.isfile(bin_path) or shutil.which(bin_path))


# Windows 文件占用相关错误码：拒绝访问 / 共享冲突 / 文件锁冲突
_BUSY_WINERRORS = {5, 32, 33}
_BUSY_ERRNOS = {errno.EACCES, errno.EPERM, errno.EBUSY}


def _is_file_busy(exc):
    """是否为「文件被其他程序占用」类错误（Windows WinError 32 等）。"""
    if isinstance(exc, PermissionError):
        return True
    if getattr(exc, 'winerror', None) in _BUSY_WINERRORS:
        return True
    return getattr(exc, 'errno', None) in _BUSY_ERRNOS


def _retry_io(op, *args, **kwargs):
    """执行文件操作；Windows 下遇到文件占用时短时退避重试。

    ffmpeg 刚写完的输出文件可能被系统索引 / 杀毒软件 / 播放器短暂占用，
    此时立刻删除或重命名目录会抛出 WinError 32（另一个程序正在使用此文件）。
    重试可跨过这段极短的占用窗口；非占用错误立即抛出，避免掩盖真实原因。
    """
    attempts = 10 if os.name == 'nt' else 1
    delay = 0.2
    for i in range(attempts):
        try:
            return op(*args, **kwargs)
        except OSError as e:
            if not _is_file_busy(e) or i == attempts - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 1.5, 1.0)


def _close_upload_stream(upload_file):
    """保存到磁盘后立即关闭上传流。

    Windows 下浏览器上传的临时文件句柄若不及时释放，可能在后继处理
    （ffprobe / ffmpeg / 目录重命名）时表现为「文件正在使用」。
    """
    for obj in (upload_file, getattr(upload_file, 'stream', None)):
        close = getattr(obj, 'close', None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def notify_admins_pending_music(title, username, music_id=None):
    """通知所有管理员有新的音频公开申请待审核（邮件 + Bot 群消息）。"""
    from services.mail import notify_admins_pending, review_pending as build_pending_html
    subject = f'[音频审核] {username} 申请公开「{title}」'
    body = (
        f'管理员您好，\n\n'
        f'用户 {username} 提交了一条大喇叭音频公开申请「{title}」。\n'
        f'请尽快前往管理后台审核。\n'
    )
    html = build_pending_html(title, username, '一条大喇叭音频公开申请')
    notify_admins_pending('pending_music', subject, body, html)

    from services.message_hub import notify_pending
    notify_pending('pending_music', title, username, action='申请公开', item_id=music_id)


# 内存中的上传任务进度表：task_id -> {task_id, status, percent, message, ...}
_upload_tasks = {}
_upload_tasks_lock = threading.Lock()


def _rewrite_playlist_segments(playlist_path, music_id):
    """将 m3u8 中的相对分片路径改写为绝对 URL 路径（/music/<id>/<分片>.ts）。

    播放器（含游戏端）以 m3u8 的 URL（/music/<id>.m3u8）为基准解析分片，
    相对路径会解析到 /music/seg_000.ts 导致 404，因此改为绝对路径。
    """
    def _rewrite():
        with open(playlist_path, 'r', encoding='utf-8') as f:
            lines = f.read().splitlines()
        out = []
        for line in lines:
            if line and not line.startswith('#') and line.endswith('.ts'):
                out.append(f'/music/{music_id}/{os.path.basename(line)}')
            else:
                out.append(line)
        with open(playlist_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')

    # ffmpeg 刚退出时 m3u8 可能仍被系统短暂占用，Windows 下需重试
    _retry_io(_rewrite)


def _probe_duration(src_path):
    """用 ffprobe 探测音频时长（秒），失败返回 None（进度降级为不确定）。"""
    try:
        proc = subprocess.run(
            [FFPROBE_BIN, '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', src_path],
            **popen_kwargs(capture_output=True, timeout=60),
        )
        if proc.returncode == 0:
            val = (decode_output(proc.stdout) or '').strip()
            try:
                return float(val) if val else None
            except ValueError:
                return None
    except Exception:
        pass
    return None


def _probe_bitrate(src_path):
    """用 ffprobe 探测音频流码率（bps），失败返回 None。

    如果输入源本身的码率低于目标码率，转码时应保持原码率而非有损压缩。
    """
    try:
        proc = subprocess.run(
            [FFPROBE_BIN, '-v', 'error', '-select_streams', 'a:0',
             '-show_entries', 'stream=bit_rate',
             '-of', 'default=noprint_wrappers=1:nokey=1', src_path],
            **popen_kwargs(capture_output=True, timeout=60),
        )
        if proc.returncode == 0:
            val = (decode_output(proc.stdout) or '').strip()
            try:
                return int(val) if val and val != 'N/A' else None
            except (ValueError, TypeError):
                return None
    except Exception:
        pass
    return None


def _build_transcode_cmd(src_path, playlist_path, seg_pattern, mp3_path, progress_file,
                         aac_bitrate=None, mp3_bitrate=None):
    """构造 ffmpeg 转码命令。

    aac_bitrate / mp3_bitrate：输入音频本身的码率（bps）。
    如果输入码率低于目标码率，则使用输入码率（避免有损压缩放大质量损失）；
    如果输入码率高于或无法检测，则使用预设的目标码率。
    目标码率：AAC→128k、MP3→192k。
    """
    AAC_TARGET = 128000   # 128 kbps
    MP3_TARGET = 192000   # 192 kbps

    aac_out = '128k' if aac_bitrate is None else f'{min(aac_bitrate, AAC_TARGET) // 1000}k'
    mp3_out = '192k' if mp3_bitrate is None else f'{min(mp3_bitrate, MP3_TARGET) // 1000}k'

    cmd = [
        FFMPEG_BIN, '-y', '-loglevel', 'error', '-nostats',
        '-threads', str(FFMPEG_THREADS),
        '-i', src_path,
        # 输出1：HLS 流（AAC）
        '-map', '0:a', '-c:a', 'aac', '-b:a', aac_out, '-ac', '2',
        '-hls_time', str(HLS_SEGMENT_SECONDS),
        '-hls_list_size', '0',
        '-hls_segment_filename', seg_pattern,
        '-f', 'hls', playlist_path,
        # 输出2：MP3（唱片文件）
        '-map', '0:a', '-c:a', 'libmp3lame', '-b:a', mp3_out, '-ac', '2',
        '-id3v2_version', '3', mp3_path,
        '-progress', progress_file,
    ]
    return cmd


def _read_transcode_percent(progress_file, playlist_path, duration):
    """读取 ffmpeg 转码进度百分比（0~99），无法计算时返回 None。"""
    if not duration:
        return None
    pct = None
    # 方法1：-progress 文件
    try:
        if os.path.isfile(progress_file):
            with open(progress_file, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            for line in content.splitlines():
                if line.startswith('out_time_us='):
                    try:
                        us = int(line.split('=', 1)[1])
                    except ValueError:
                        us = None
                    if us is not None:
                        pct = us / 1_000_000.0 / duration * 100
    except Exception:
        pct = None
    # 方法2：m3u8 分片累计时长
    try:
        if os.path.isfile(playlist_path):
            seg_dur = 0.0
            with open(playlist_path, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('#EXTINF:'):
                        try:
                            seg_dur += float(line.split(':', 1)[1].split(',', 1)[0])
                        except (ValueError, IndexError):
                            pass
            if seg_dur > 0:
                pct2 = seg_dur / duration * 100
                pct = max(pct or 0.0, pct2)
    except Exception:
        pass
    if pct is None:
        return None
    return min(99.0, max(0.0, pct))


def _insert_music_record(user_id, username, title, status, tags='', music_id=None):
    """插入音频记录并返回 ID（并发安全）；失败抛异常。

    主键 id 由雪花算法统一生成（不再依赖自增），因此并发插入天然不会冲突。
    """
    try:
        if music_id is None:
            music_id = next_id()
        with transaction() as conn:
            conn.execute(
                "INSERT INTO music (id, user_id, username, title, file_path, status, tags, created_at) "
                "VALUES (?, ?, ?, ?, '', ?, ?, ?)",
                (music_id, user_id, username, title, status, parse_tags(tags), _now()),
            )
        return int(music_id)
    except Exception as e:
        raise RuntimeError(f'插入音频记录失败: {str(e)}')


def _finalize_music_files(work_dir, music_id):
    """转码完成后：删除原音频源文件与临时日志 → 改写 m3u8 绝对路径 → 目录重命名。"""
    playlist_path = os.path.join(work_dir, 'index.m3u8')
    _rewrite_playlist_segments(playlist_path, music_id)
    for name in os.listdir(work_dir):
        if name.startswith('source.') or name in ('progress.log', 'transcode.err'):
            try:
                # 源文件可能仍被杀毒软件扫描，占用时重试，失败也不影响成品
                _retry_io(os.remove, os.path.join(work_dir, name))
            except OSError:
                pass
    final_dir = _music_dir(music_id)
    if os.path.isdir(final_dir):
        shutil.rmtree(final_dir, ignore_errors=True)
    # Windows 上刚生成的 mp3 / ts 分片可能被系统或播放器短暂占用，重命名目录需重试
    _retry_io(shutil.move, work_dir, final_dir)

    conn = get_db()
    try:
        conn.execute(
            "UPDATE music SET file_path = ? WHERE id = ?",
            (f'music/{music_id}/index.m3u8', music_id),
        )
        conn.commit()
    finally:
        conn.close()


def _cleanup_music_record(music_id):
    """删除转码失败时残留的数据库记录与文件目录。"""
    if not music_id:
        return
    try:
        conn = get_db()
        conn.execute("DELETE FROM music WHERE id = ?", (music_id,))
        conn.commit()
        conn.close()
    except Exception:
        pass
    shutil.rmtree(_music_dir(music_id), ignore_errors=True)


def upload_music(user_id, username, title, is_public, upload_file, ip_address, tags=''):
    """同步上传音频并转码为 HLS（m3u8）。返回 (success, data_or_error)。"""
    if not upload_file or not upload_file.filename:
        return False, '请选择要上传的音频文件'
    if not title:
        return False, '请填写音频名称'

    filename = upload_file.filename
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext not in MUSIC_ALLOWED_EXTENSIONS:
        return False, f'不支持的音频格式，仅支持：{"、".join(sorted(MUSIC_ALLOWED_EXTENSIONS))}'

    work_dir = os.path.join(UPLOAD_MUSIC_DIR, f'.tmp_{uuid.uuid4().hex}')
    os.makedirs(work_dir, exist_ok=True)

    music_id = None
    try:
        src_path = os.path.join(work_dir, f'source.{ext}')
        upload_file.save(src_path)
        _close_upload_stream(upload_file)

        playlist_path = os.path.join(work_dir, 'index.m3u8')
        seg_pattern = os.path.join(work_dir, 'seg_%03d.ts')
        mp3_path = os.path.join(work_dir, 'index.mp3')
        progress_file = os.path.join(work_dir, 'progress.log')
        cmd = _build_transcode_cmd(src_path, playlist_path, seg_pattern, mp3_path, progress_file)
        if _bin_missing(FFMPEG_BIN):
            raise RuntimeError(FFMPEG_MISSING_MSG)
        proc = _retry_io(subprocess.run, cmd, **popen_kwargs(capture_output=True, timeout=300))
        if proc.returncode != 0 or not os.path.isfile(playlist_path) or not os.path.isfile(mp3_path):
            detail = (decode_output(proc.stderr) or decode_output(proc.stdout) or '')[-400:]
            raise RuntimeError(f'音频转码失败：{detail}')

        status = STATUS_PENDING if is_public else STATUS_PRIVATE
        music_id = _insert_music_record(user_id, username, title, status, tags)
        if not music_id:
            raise RuntimeError('音频记录创建失败')

        _finalize_music_files(work_dir, music_id)

        log_module('music', 'INFO', 'Music', '上传大喇叭音频', music_id=music_id, user_id=user_id,
            username=username, title=title, status=status, tags=parse_tags(tags), ip=ip_address)
        return True, {'music_id': music_id, 'title': title}
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        _cleanup_music_record(music_id)
        return False, FILE_BUSY_MSG if _is_file_busy(e) else str(e)


def start_upload(user_id, username, title, is_public, upload_file, ip_address, tags=''):
    """开始异步上传任务，立即返回 task_id，转码在后台线程执行。"""
    if not upload_file or not upload_file.filename:
        return False, '请选择要上传的音频文件'
    if not title:
        return False, '请填写音频名称'

    upload_file.seek(0, os.SEEK_END)
    file_size = upload_file.tell()
    upload_file.seek(0)
    if file_size > AUDIO_MAX_BYTES:
        return False, f'音频文件大小不能超过 {AUDIO_MAX_BYTES // (1024*1024)}MB'

    filename = upload_file.filename
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext not in MUSIC_ALLOWED_EXTENSIONS:
        return False, f'不支持的音频格式，仅支持：{"、".join(sorted(MUSIC_ALLOWED_EXTENSIONS))}'

    # 音频安全校验（扩展名白名单 + 危险类型拦截 + 文件头魔数）
    from services.firewall.protection.file_guard import check_upload, KIND_AUDIO
    ok, message = check_upload(
        upload_file, KIND_AUDIO,
        max_bytes=AUDIO_MAX_BYTES,
        allowed_extensions=MUSIC_ALLOWED_EXTENSIONS,
        source='music',
    )
    if not ok:
        return False, message

    task_id = uuid.uuid4().hex
    work_dir = os.path.join(UPLOAD_MUSIC_DIR, f'.tmp_{task_id}')
    os.makedirs(work_dir, exist_ok=True)
    src_path = os.path.join(work_dir, f'source.{ext}')
    upload_file.save(src_path)
    _close_upload_stream(upload_file)

    task = {
        'task_id': task_id,
        'status': 'transcoding',
        'percent': 0,
        'message': '正在准备转码…',
        'duration': _probe_duration(src_path),
        'error': '',
        'music_id': None,
        'title': title,
        'link': '',
        'created_at': time.time(),
    }
    with _upload_tasks_lock:
        _upload_tasks[task_id] = task
        _prune_upload_tasks()

    threading.Thread(
        target=_run_upload_task,
        args=(task_id, user_id, username, title, is_public,
              work_dir, src_path, ip_address, tags, None),
        daemon=True,
    ).start()
    return True, {'task_id': task_id}


def _prune_upload_tasks():
    """清理超过 TTL 的任务，防止内存无限增长（调用方须持有锁）。"""
    now = time.time()
    stale = [k for k, v in _upload_tasks.items()
             if now - v.get('created_at', 0) > UPLOAD_TASK_TTL]
    for k in stale:
        _upload_tasks.pop(k, None)


def _set_task(task_id, **kwargs):
    """更新内存中的任务进度（线程安全）。"""
    with _upload_tasks_lock:
        if task_id in _upload_tasks:
            _upload_tasks[task_id].update(kwargs)


def _run_upload_task(task_id, user_id, username, title, is_public,
                     work_dir, src_path, ip_address, tags='', music_id=None):
    """后台线程：运行 ffmpeg 转码（HLS+MP3），轮询进度，成功后落库。"""
    try:
        playlist_path = os.path.join(work_dir, 'index.m3u8')
        seg_pattern = os.path.join(work_dir, 'seg_%03d.ts')
        mp3_path = os.path.join(work_dir, 'index.mp3')
        progress_file = os.path.join(work_dir, 'progress.log')
        err_log = os.path.join(work_dir, 'transcode.err')
        # 探测输入音频码率，低于目标码率时保持原码率不压缩
        bitrate = _probe_bitrate(src_path)
        cmd = _build_transcode_cmd(
            src_path, playlist_path, seg_pattern, mp3_path, progress_file,
            aac_bitrate=bitrate, mp3_bitrate=bitrate,
        )

        with _upload_tasks_lock:
            duration = _upload_tasks.get(task_id, {}).get('duration')

        _set_task(task_id, status='transcoding', percent=0, message='正在转码… 0%')

        if _bin_missing(FFMPEG_BIN):
            raise RuntimeError(FFMPEG_MISSING_MSG)

        with open(err_log, 'w', encoding='utf-8', errors='replace') as errf:
            proc = _retry_io(
                subprocess.Popen,
                cmd, **popen_kwargs(stdout=subprocess.DEVNULL, stderr=errf),
            )
            deadline = time.time() + 300
            try:
                while proc.poll() is None:
                    pct = _read_transcode_percent(progress_file, playlist_path, duration)
                    if pct is not None:
                        p = round(pct, 1)
                        _set_task(task_id, percent=p, message=f'正在转码… {p:.0f}%')
                    if time.time() > deadline:
                        proc.kill()
                        proc.wait()
                        raise RuntimeError('音频转码超时')
                    time.sleep(0.2)
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

        with open(err_log, 'r', encoding='utf-8', errors='replace') as f:
            stderr = f.read()

        if proc.returncode != 0 or not os.path.isfile(playlist_path) or not os.path.isfile(mp3_path):
            detail = (stderr or '')[-400:]
            raise RuntimeError(f'音频转码失败：{detail}' if detail else '音频转码失败')

        status = STATUS_PENDING if is_public else STATUS_PRIVATE
        music_id = _insert_music_record(user_id, username, title, status, tags, music_id)
        if not music_id:
            raise RuntimeError('音频记录创建失败')
        _finalize_music_files(work_dir, music_id)

        log_module('music', 'INFO', 'Music', '上传大喇叭音频', music_id=music_id, user_id=user_id,
            username=username, title=title, status=status, tags=parse_tags(tags), ip=ip_address)
        if is_public:
            notify_admins_pending_music(title, username, music_id=music_id)
        _set_task(task_id, status='done', percent=100, message='转码完成', music_id=music_id)
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        _set_task(task_id, status='error', message='转码失败',
                  error=FILE_BUSY_MSG if _is_file_busy(e) else str(e))
        log_module('music', 'ERROR', 'Music', '上传大喇叭音频失败', user_id=user_id, title=title,
            error=str(e), ip=ip_address)


def get_upload_progress(task_id):
    """获取上传任务进度。返回任务 dict 副本；任务不存在返回 None。"""
    with _upload_tasks_lock:
        task = _upload_tasks.get(task_id)
        return dict(task) if task else None