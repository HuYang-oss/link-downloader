"""macOS 移植适配离线与系统能力回归测试。"""
import os
import stat
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class MacOSPortTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_paths_and_tools(self):
        from app import browser, config, core, pan
        self.assertTrue(config.data_root().endswith(os.path.join('Library', 'Application Support', 'LinkDownloader')))
        ff = config.ffmpeg_dir()
        self.assertIsNotNone(ff)
        self.assertTrue(os.access(os.path.join(ff, 'ffmpeg'), os.X_OK))
        js = core._find_js_runtimes(verify=False)
        self.assertIn('deno', js)
        eng = pan.engine_path()
        self.assertTrue(os.path.isfile(eng) and os.access(eng, os.X_OK))
        self.assertTrue(browser.available())
        bpath, bname = browser.find_browser()
        self.assertTrue(bpath and os.path.isfile(bpath) and bname)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_secure_store_keychain_and_file_mode(self):
        from app import secure_store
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
    def test_single_instance_lock_and_activation(self):
        from app.single_instance import SingleInstance
        name = f'linkdownloader-test-{os.getpid()}-{int(time.time())}'
        first = SingleInstance(name)
        self.assertTrue(first.primary)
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

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_macos_ca_bundle(self):
        import certifi
        from app import platform_utils
        orig_where = certifi.where
        with tempfile.TemporaryDirectory() as td:
            saved = {k: os.environ.pop(k, None) for k in ('SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE')}
            try:
                bundle = platform_utils.ensure_macos_ca_bundle(td)
                if bundle:
                    self.assertTrue(os.path.isfile(bundle))
                    self.assertEqual(os.environ.get('SSL_CERT_FILE'), bundle)
                    self.assertEqual(os.environ.get('REQUESTS_CA_BUNDLE'), bundle)
                    self.assertEqual(os.environ.get('CURL_CA_BUNDLE'), bundle)
                    self.assertEqual(certifi.where(), bundle)
            finally:
                certifi.where = orig_where
                for k in ('SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'):
                    os.environ.pop(k, None)
                    if saved[k] is not None:
                        os.environ[k] = saved[k]


if __name__ == '__main__':
    unittest.main(verbosity=2)
