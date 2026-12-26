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
