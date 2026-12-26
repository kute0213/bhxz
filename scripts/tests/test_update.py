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
    """速度都是 0（或返回非 ZIP）时必须重新测速，拿到可用镜像后立即停止重试。"""
    code = (
        "import update\n"
        "calls = []\n"
        "def fake(branch):\n"
        "    calls.append(branch)\n"
        "    speed = 0.0 if len(calls) < 3 else 51200.0\n"
        "    return [{'name': 'a', 'speed': speed, 'is_zip': speed > 0}]\n"
        "update.speedtest = fake\n"
        "ranked = update.speedtest_with_retry('main', attempts=5)\n"
        "assert len(calls) == 3, calls\n"
        "assert ranked[0]['speed'] == 51200.0\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_speedtest_gives_up_after_max_attempts():
    """一直无可用镜像时按上限轮数重测后返回空列表（交给主流程无限重试）。"""
    code = (
        "import update\n"
        "calls = []\n"
        "def fake(branch):\n"
        "    calls.append(branch)\n"
        "    return [{'name': 'a', 'speed': 0.0, 'is_zip': False}]\n"
        "update.speedtest = fake\n"
        "ranked = update.speedtest_with_retry('main', attempts=3)\n"
        "assert len(calls) == 3, calls\n"
        "assert ranked == []\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_speedtest_filters_html_error_pages():
    """返回 HTML 错误页（非 PK）的镜像不能被当成可用镜像。"""
    code = (
        "import update\n"
        "results = [\n"
        "    {'name': 'html', 'speed': 999999.0, 'is_zip': False},\n"
        "    {'name': 'slow-zip', 'speed': 10.0, 'is_zip': True},\n"
        "]\n"
        "usable = update._usable(results)\n"
        "assert [r['name'] for r in usable] == ['slow-zip'], usable\n"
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


def test_main_retries_forever_by_default():
    """默认（UPDATE_ATTEMPTS=None）无限重试，直到下载成功。"""
    code = (
        "import update\n"
        "assert update.UPDATE_ATTEMPTS is None\n"
        "calls = {'speed': 0, 'download': 0}\n"
        "def fake_speed(branch):\n"
        "    calls['speed'] += 1\n"
        "    return [{'name': 'a', 'template': 't', 'speed': 1024.0, 'is_zip': True}]\n"
        "def fake_dl(ranked, branch):\n"
        "    calls['download'] += 1\n"
        "    return calls['download'] >= 8\n"
        "update.speedtest_with_retry = fake_speed\n"
        "update.update_via_download = fake_dl\n"
        "update.install_requirements = lambda: True\n"
        "update.log = lambda *a, **k: None\n"
        "update._out = lambda *a, **k: None\n"
        "update._wait = lambda seconds: None\n"
        "assert update.main() is True\n"
        "assert calls == {'speed': 8, 'download': 8}, calls\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_main_gives_up_after_max_rounds():
    """显式传入 max_rounds 时按轮数退出，便于测试与特殊场景。"""
    code = (
        "import update\n"
        "calls = {'speed': 0}\n"
        "def fake_speed(branch):\n"
        "    calls['speed'] += 1\n"
        "    return [{'name': 'a', 'template': 't', 'speed': 1024.0, 'is_zip': True}]\n"
        "update.speedtest_with_retry = fake_speed\n"
        "update.update_via_download = lambda ranked, branch: False\n"
        "update.install_requirements = lambda: True\n"
        "update.log = lambda *a, **k: None\n"
        "update._out = lambda *a, **k: None\n"
        "update._wait = lambda seconds: None\n"
        "assert update.main(max_rounds=3) is False\n"
        "assert calls['speed'] == 3, calls\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_mirror_registry_is_expandable_and_deduped():
    """三类镜像入口统一展开成模板，且不产生重复模板。"""
    code = (
        "import update\n"
        "assert update.DIRECT_PROVIDERS\n"
        "assert update._PREFIX_PROXIES\n"
        "assert update._HOST_MIRRORS\n"
        "mirrors = update.build_mirrors()\n"
        "assert len(mirrors) > 30, len(mirrors)\n"
        "templates = [t for _, t in mirrors]\n"
        "assert len(templates) == len(set(templates)), '存在重复镜像模板'\n"
        "for _, tpl in mirrors:\n"
        "    assert '{repo}' in tpl and '{branch}' in tpl, tpl\n"
        "    assert update.build_url(tpl, 'main').startswith('http'), tpl\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_install_requirements_prefers_uv_then_pip():
    """有 uv 时优先 uv，失败再退回 pip；都失败返回 False 而不是抛异常。"""
    code = (
        "import update\n"
        "calls = []\n"
        "update._find_uv = lambda: '/usr/bin/uv'\n"
        "def fake_run(cmd):\n"
        "    calls.append(cmd)\n"
        "    return 0 if cmd[0] == '/usr/bin/uv' else -1\n"
        "update._run_quiet = fake_run\n"
        "import os, tempfile\n"
        "req = os.path.join(tempfile.gettempdir(), 'bhxz_req_test.txt')\n"
        "open(req, 'w').close()\n"
        "update.REQUIREMENTS_FILE = req\n"
        "assert update.install_requirements() is True\n"
        "assert calls and calls[0][0] == '/usr/bin/uv', calls\n"
        "assert '--python' in calls[0], calls\n"
        "calls.clear()\n"
        "update._find_uv = lambda: None\n"
        "update._run_quiet = lambda cmd: (calls.append(cmd), 0)[1]\n"
        "assert update.install_requirements() is True\n"
        "assert calls[0][1:3] == ['-m', 'pip'], calls\n"
        "calls.clear()\n"
        "update._run_quiet = lambda cmd: (calls.append(cmd), -1)[1]\n"
        "assert update.install_requirements() is False\n"
        "assert any('ensurepip' in c for c in calls), calls\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')


def test_fmt_size_reads_naturally():
    """下载进度单位：B / KB / MB 都要能读，且不再出现 0KB/0KB。"""
    code = (
        "import update\n"
        "assert update._fmt_size(0) == '0B'\n"
        "assert update._fmt_size(512) == '512B'\n"
        "assert update._fmt_size(2048) == '2.0KB'\n"
        "assert update._fmt_size(3 * 1024 * 1024) == '3.0MB'\n"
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
