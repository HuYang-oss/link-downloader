"""macOS 移植适配离线与系统能力回归测试。"""
import importlib.util
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class MacOSPortTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_paths_and_tools(self):
        from app import browser, config, core, pan
        self.assertTrue(config.data_root().endswith(os.path.join('Library', 'Application Support', 'LinkDownloader')))
        self.assertEqual(config.BROWSERS[0], 'safari')
        in_ci = bool(os.environ.get('CI'))
        ff = config.ffmpeg_dir()
        if ff or not in_ci:
            self.assertIsNotNone(ff)
            self.assertTrue(os.access(os.path.join(ff, 'ffmpeg'), os.X_OK))
        js = core._find_js_runtimes(verify=False)
        if js or not in_ci:
            self.assertIn('deno', js)
        eng = pan.engine_path()
        if os.path.exists(eng) or not in_ci:
            self.assertTrue(os.path.isfile(eng) and os.access(eng, os.X_OK))
        if browser.available() or not in_ci:
            self.assertTrue(browser.available())
            bpath, bname = browser.find_browser()
            self.assertTrue(bpath and os.path.isfile(bpath) and bname)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_secure_store_keychain_and_file_mode(self):
        from app import secure_store
        if not secure_store.available() and os.environ.get('CI'):
            self.skipTest('Keychain locked in CI runner')
        self.assertTrue(secure_store.available())
        hx = secure_store.get_macos_master_key_hex()
        self.assertEqual(len(hx), 64)
        bytes.fromhex(hx)
        plain = b'sensitive_cookie_SESSDATA=xyz123'
        blob = secure_store.protect(plain)
        self.assertTrue(blob.startswith(secure_store.MAGIC))
        self.assertNotIn(b'xyz123', blob)
        self.assertEqual(secure_store.unprotect(blob), plain)
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, 'secret.bin')
            secure_store.write(p, plain)
            mode = stat.S_IMODE(os.stat(p).st_mode)
            self.assertEqual(mode, 0o600)
            self.assertEqual(secure_store.read(p), plain)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_secure_store_non44_never_overwrites(self):
        from app import secure_store
        saved_key = secure_store._mac_key_bytes
        try:
            # 1) 非 44 错误码（如钥匙串暂时锁定）绝不覆盖现有密钥，且恢复后仍可正常读取
            secure_store._mac_key_bytes = None
            calls = []

            def fake_run_locked(cmd, **kw):
                calls.append(cmd)
                return types.SimpleNamespace(returncode=36, stdout='', stderr='keychain locked')

            with mock.patch.object(secure_store.subprocess, 'run', side_effect=fake_run_locked):
                self.assertIsNone(secure_store._get_mac_key())
            self.assertEqual(len(calls), 1)
            self.assertIn('find-generic-password', calls[0])

            # 随后模拟恢复正常（返回码 0），必须可以重试成功
            valid_hex = 'ab' * 32
            with mock.patch.object(
                secure_store.subprocess,
                'run',
                return_value=types.SimpleNamespace(returncode=0, stdout=valid_hex + '\n', stderr=''),
            ):
                key = secure_store._get_mac_key()
            self.assertEqual(key, bytes.fromhex(valid_hex))

            # 2) 返回码 44（未找到）才允许创建新密钥，且写入命令不得含 -U
            secure_store._mac_key_bytes = None
            write_inputs = []

            def fake_run_44(cmd, **kw):
                if 'find-generic-password' in cmd:
                    return types.SimpleNamespace(returncode=44, stdout='', stderr='')
                write_inputs.append(kw.get('input', ''))
                return types.SimpleNamespace(returncode=0, stdout='', stderr='')

            with mock.patch.object(secure_store.subprocess, 'run', side_effect=fake_run_44):
                created = secure_store._get_mac_key()
            self.assertEqual(len(created), 32)
            self.assertEqual(len(write_inputs), 1)
            self.assertNotIn(' -U ', write_inputs[0])
        finally:
            secure_store._mac_key_bytes = saved_key

    def test_core_update_source_command_uv_fallback(self):
        from app import core_update
        with mock.patch.object(importlib.util, 'find_spec', return_value=object()):
            exe, args = core_update.source_update_command('nightly')
        self.assertTrue(exe)
        self.assertIn('-m', args)
        self.assertIn('pip', args)
        self.assertIn('--pre', args)

        with mock.patch.object(importlib.util, 'find_spec', return_value=None), \
             mock.patch.object(shutil, 'which', return_value='/opt/homebrew/bin/uv'):
            exe, args = core_update.source_update_command('stable')
        self.assertEqual(exe, '/opt/homebrew/bin/uv')
        self.assertEqual(args[:3], ['pip', 'install', '--python'])
        self.assertIn('yt-dlp[default,curl-cffi]', args)

        with mock.patch.object(importlib.util, 'find_spec', return_value=None), \
             mock.patch.object(shutil, 'which', return_value=None):
            with self.assertRaises(RuntimeError):
                core_update.source_update_command()

    def test_comments_write_xlsx_without_os_uname(self):
        from app import comments
        res = comments.Result(meta={'title': 't', 'owner': 'o', 'url': 'https://x', 'platform': 'B站'},
                              comments=[], options=comments.Options(formats=('xlsx',)))
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, '评论.xlsx')
            with mock.patch.object(os, 'uname', side_effect=AttributeError('Windows has no os.uname'), create=True):
                comments.write_xlsx(res, p)
            self.assertTrue(os.path.isfile(p) and os.path.getsize(p) > 0)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_single_instance_lock_and_activation(self):
        from app.single_instance import SingleInstance
        name = f'linkdownloader-test-{os.getpid()}-{int(time.time())}'
        first = SingleInstance(name)
        self.assertTrue(first.primary)
        self.assertIn(f'-{os.getuid()}-', first._sock_path)
        self.assertEqual(stat.S_IMODE(os.stat(first._sock_path).st_mode), 0o600)
        try:
            second = SingleInstance(name)
            self.assertFalse(second.primary)
            second.close()
            # 轮询最多 1s 等待 socket 读线程设置唤醒标记
            got = False
            for _ in range(20):
                if first.activation_requested():
                    got = True
                    break
                time.sleep(0.05)
            self.assertTrue(got)
        finally:
            first.close()
        third = SingleInstance(name)
        self.assertTrue(third.primary)
        third.close()

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_proc_job_process_group_cleanup(self):
        from app import proc_job
        proc_job.install()
        with tempfile.TemporaryDirectory() as td:
            pid_file = os.path.join(td, 'grandchild.pid')
            p = subprocess.Popen(['/bin/sh', '-c', f'sleep 30 & echo $! > "{pid_file}"; wait'])
            try:
                self.assertEqual(os.getpgid(p.pid), p.pid)
                for _ in range(20):
                    if os.path.isfile(pid_file) and os.path.getsize(pid_file) > 0:
                        break
                    time.sleep(0.05)
                with open(pid_file, encoding='utf-8') as f:
                    gc_pid = int(f.read().strip())
                proc_job.terminate_proc(p, timeout=1.0)
                self.assertIsNotNone(p.poll())
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    try:
                        os.kill(gc_pid, 0)
                        time.sleep(0.05)
                    except ProcessLookupError:
                        break
                with self.assertRaises(ProcessLookupError):
                    os.kill(gc_pid, 0)
            finally:
                if p.poll() is None:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except OSError:
                        pass

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_trash_redact_and_ui_flags(self):
        from app import logsafe, platform_utils, titlebar, update_ui
        fd, tmp_path = tempfile.mkstemp(prefix='ld_trash_test_', suffix='.txt')
        os.close(fd)
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write('temp')
        self.assertTrue(platform_utils.move_to_trash(tmp_path))
        self.assertFalse(os.path.exists(tmp_path))

        red = logsafe.redact('open /Users/alice/Downloads/a.mp4?sign=secret123')
        self.assertEqual(red, 'open ~/Downloads/a.mp4?sign=***')
        self.assertEqual(titlebar.CAPTION_W, 0)
        self.assertFalse(update_ui.can_install({'digest': 'abc', 'download': 'https://x', 'name': 'a-setup.exe'}))

    def test_system_proxy_and_tg_proxy(self):
        from app import platform_utils, tg
        with mock.patch.object(platform_utils.urllib.request, 'getproxies', return_value={'https': 'https://127.0.0.1:7890'}):
            self.assertEqual(platform_utils.system_proxy(), 'http://127.0.0.1:7890')
            self.assertEqual(tg.system_proxy(), 'http://127.0.0.1:7890')
        with mock.patch.object(platform_utils.urllib.request, 'getproxies', return_value={'socks': 'socks4a://127.0.0.1:1080'}):
            self.assertEqual(platform_utils.system_proxy(), 'socks5://127.0.0.1:1080')
            self.assertEqual(tg.system_proxy(), 'socks5://127.0.0.1:1080')

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_macos_ca_bundle_and_cache(self):
        import certifi
        from app import platform_utils
        orig_where = certifi.where
        with tempfile.TemporaryDirectory() as td:
            saved = {k: os.environ.pop(k, None) for k in ('SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE')}
            try:
                bundle = platform_utils.ensure_macos_ca_bundle(td)
                self.assertTrue(os.path.isfile(os.path.join(td, 'macos-ca-bundle.meta')))
                if bundle:
                    self.assertTrue(os.path.isfile(bundle))
                    self.assertEqual(os.environ.get('SSL_CERT_FILE'), bundle)
                    self.assertEqual(os.environ.get('REQUESTS_CA_BUNDLE'), bundle)
                    self.assertEqual(os.environ.get('CURL_CA_BUNDLE'), bundle)
                    self.assertEqual(certifi.where(), bundle)
                # 第二次调用（清掉 env 后）必须命中 .meta 缓存，不启动 security/openssl 子进程
                for k in ('SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'):
                    os.environ.pop(k, None)
                with mock.patch.object(platform_utils.subprocess, 'run', side_effect=AssertionError('cache missed')):
                    bundle2 = platform_utils.ensure_macos_ca_bundle(td)
                self.assertEqual(bundle2, bundle)
            finally:
                certifi.where = orig_where
                for k in ('SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'):
                    os.environ.pop(k, None)
                    if saved[k] is not None:
                        os.environ[k] = saved[k]

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_hotkey_mac_parse_and_danmaku_vt(self):
        from app import danmaku, hotkey
        self.assertIsNotNone(hotkey.parse_mac('Ctrl+Alt+D'))
        self.assertIsNotNone(hotkey.parse_mac('Cmd+Shift+9'))
        self.assertIsNotNone(hotkey.parse_mac('Option+F8'))
        self.assertIsNone(hotkey.parse_mac('Shift+D'))
        self.assertIsNone(hotkey.parse_mac('D'))
        self.assertIsNone(hotkey.parse_mac('Cmd+Unknown'))

        danmaku._VT_CACHE['/fake/ffmpeg'] = True
        try:
            args, used_hw = danmaku._encoder_args('/missing/ffprobe', '/missing/v.mp4', 60, '/fake/ffmpeg', hw_encode=True)
            self.assertTrue(used_hw)
            self.assertIn('h264_videotoolbox', args)
            args_sw, used_hw2 = danmaku._encoder_args('/missing/ffprobe', '/missing/v.mp4', 60, '/fake/ffmpeg', hw_encode=False)
            self.assertFalse(used_hw2)
            self.assertIn('libx264', args_sw)
        finally:
            danmaku._VT_CACHE.pop('/fake/ffmpeg', None)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_browser_plain_open_mac_windows(self):
        from app import browser
        old_saw, old_at = browser._plain_saw_window, browser._plain_opened_at
        try:
            # 1) 启动前 15 秒尚未检测到窗口时返回 True（避免慢启动误判）
            browser._plain_saw_window = False
            browser._plain_opened_at = time.monotonic()
            with mock.patch.object(browser, 'profile_processes', return_value=[(99999, True)]), \
                 mock.patch.object(browser, '_mac_window_counts', return_value={}):
                self.assertTrue(browser.plain_open())

            # 2) 一旦见过窗口，之后所有窗口被关闭即使主进程仍在 Dock 也返回 False
            with mock.patch.object(browser, 'profile_processes', return_value=[(99999, True)]), \
                 mock.patch.object(browser, '_mac_window_counts', return_value={99999: 1}):
                self.assertTrue(browser.plain_open())
            with mock.patch.object(browser, 'profile_processes', return_value=[(99999, True)]), \
                 mock.patch.object(browser, '_mac_window_counts', return_value={}):
                self.assertFalse(browser.plain_open())
        finally:
            browser._plain_saw_window, browser._plain_opened_at = old_saw, old_at


if __name__ == '__main__':
    unittest.main(verbosity=2)
