"""一键更新脚本测试：Windows GBK 控制台兼容与静默开关。

通过子进程模拟中文 Windows 默认的 GBK 输出编码，验证进度条 / 日志输出
不会因无法编码 ``░`` 等字符而中断。
"""

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]

_PROGRESS_CODE = (
    "import update\n"
    "update._print_progress(1024, 2048, 1024)\n"
    "update.log('编码测试: ░ █ 与中文')\n"
)


def _run(code, *extra_args, **env_overrides):
    env = dict(os.environ)
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, '-c', code, *extra_args],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
    )


def test_progress_output_survives_gbk_console():
    proc = _run(_PROGRESS_CODE, PYTHONIOENCODING='gbk')
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
    # 不支持的字符应被替换而不是抛异常
    assert proc.stdout


def test_quiet_env_discards_all_output():
    proc = _run(_PROGRESS_CODE, PYTHONIOENCODING='gbk',
                BHXZ_UPDATE_QUIET='1')
    assert proc.returncode == 0
    assert proc.stdout.strip() == b''


def test_quiet_flag_discards_all_output():
    proc = _run(_PROGRESS_CODE, '--quiet', PYTHONIOENCODING='gbk')
    assert proc.returncode == 0
    assert proc.stdout.strip() == b''


def test_ascii_progress_fallback_when_block_char_unsupported():
    code = (
        "import update\n"
        "assert update.BAR_EMPTY == '-'\n"
        "assert update.BAR_FILLED in ('#', '█')\n"
    )
    proc = _run(code, PYTHONIOENCODING='gbk')
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_update_always_downloads_latest_branch():
    """不再查询 commit SHA，始终下载分支最新归档，并要求不使用缓存。"""
    src = (ROOT / 'update.py').read_text(encoding='utf-8')
    assert 'fetch_latest_commit' not in src
    assert 'sha_url_template' not in src
    assert "'Cache-Control': 'no-cache'" in src


def test_speedtest_retries_when_all_speeds_zero():
    """所有镜像速度都是 0 时必须重新测速，拿到非 0 后立即停止重试。"""
    code = (
        "import update\n"
        "calls = []\n"
        "def fake(branch):\n"
        "    calls.append(branch)\n"
        "    speed = 0.0 if len(calls) < 3 else 51200.0\n"
        "    return [{'name': 'a', 'speed': speed}]\n"
        "update.speedtest = fake\n"
        "ranked = update.speedtest_with_retry('main', attempts=5)\n"
        "assert len(calls) == 3, calls\n"
        "assert ranked[0]['speed'] == 51200.0\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_speedtest_gives_up_after_max_attempts():
    """速度一直是 0 时按上限轮数重试后返回最后一轮结果，不无限重试。"""
    code = (
        "import update\n"
        "calls = []\n"
        "def fake(branch):\n"
        "    calls.append(branch)\n"
        "    return [{'name': 'a', 'speed': 0.0}]\n"
        "update.speedtest = fake\n"
        "ranked = update.speedtest_with_retry('main', attempts=3)\n"
        "assert len(calls) == 3, calls\n"
        "assert ranked == [{'name': 'a', 'speed': 0.0}]\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_parse_args_has_no_branch_fallback():
    """不再回退到 main / master：解析结果始终是单个分支名。"""
    code = (
        "import update\n"
        "assert not hasattr(update, 'FALLBACK_BRANCHES')\n"
        "assert update.parse_args([]) == 'main'\n"
        "assert update.parse_args(['--branch', 'dev']) == 'dev'\n"
        "assert update.parse_args(['--branch=dev']) == 'dev'\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_download_failure_restarts_whole_flow():
    """下载失败不再换镜像续试，而是整轮重新执行（重新测速 + 重新下载）。"""
    code = (
        "import update\n"
        "calls = {'speed': 0, 'download': 0}\n"
        "def fake_speed(branch):\n"
        "    calls['speed'] += 1\n"
        "    return [{'name': 'a', 'template': 't', 'speed': 1024.0, 'is_zip': True}]\n"
        "def fake_dl(ranked, branch):\n"
        "    calls['download'] += 1\n"
        "    return calls['download'] >= 2\n"
        "update.speedtest_with_retry = fake_speed\n"
        "update.update_via_download = fake_dl\n"
        "update.install_requirements = lambda: None\n"
        "update.log = lambda *a, **k: None\n"
        "update._out = lambda *a, **k: None\n"
        "assert update.main() is True\n"
        "assert calls == {'speed': 2, 'download': 2}, calls\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_main_gives_up_after_max_rounds():
    """每轮都失败时按 UPDATE_ATTEMPTS 轮后退出，不无限重来。"""
    code = (
        "import update\n"
        "calls = {'speed': 0}\n"
        "def fake_speed(branch):\n"
        "    calls['speed'] += 1\n"
        "    return [{'name': 'a', 'template': 't', 'speed': 1024.0, 'is_zip': True}]\n"
        "update.speedtest_with_retry = fake_speed\n"
        "update.update_via_download = lambda ranked, branch: False\n"
        "update.install_requirements = lambda: None\n"
        "update.log = lambda *a, **k: None\n"
        "update._out = lambda *a, **k: None\n"
        "assert update.main() is False\n"
        "assert calls['speed'] == update.UPDATE_ATTEMPTS, calls\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_update_via_download_tries_single_mirror():
    """只尝试首选镜像一次，下载失败立即返回 False（不遍历备用镜像）。"""
    code = (
        "import update\n"
        "tried = []\n"
        "def fake_dl(url, dest):\n"
        "    tried.append(url)\n"
        "    return False, 'boom'\n"
        "update.download_zip = fake_dl\n"
        "update.log = lambda *a, **k: None\n"
        "ranked = [\n"
        "    {'name': 'first', 'template': 'https://a/{repo}/{branch}', 'speed': 900.0, 'is_zip': True},\n"
        "    {'name': 'second', 'template': 'https://b/{repo}/{branch}', 'speed': 800.0, 'is_zip': True},\n"
        "]\n"
        "assert update.update_via_download(ranked, 'main') is False\n"
        "assert len(tried) == 1, tried\n"
        "assert tried[0].startswith('https://a/'), tried\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
