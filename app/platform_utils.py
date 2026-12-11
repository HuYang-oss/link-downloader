"""跨平台系统能力适配（Windows / macOS）。"""
import json
import os
import re
import subprocess
import sys
import urllib.request

IS_MAC = sys.platform == 'darwin'
IS_WIN = sys.platform == 'win32'


def exe_name(name):
    """按当前平台返回可执行文件名（Windows 带 .exe，macOS/Linux 原样返回）。"""
    if IS_WIN and not name.lower().endswith('.exe'):
        return f'{name}.exe'
    return name


def ensure_macos_path():
    """从 Finder 启动 .app 时系统默认 PATH 不含 Homebrew 目录，补齐常见可执行路径。"""
    if not IS_MAC:
        return
    extra = [
        '/opt/homebrew/bin',
        '/opt/homebrew/sbin',
        '/usr/local/bin',
        os.path.expanduser('~/.deno/bin'),
        os.path.expanduser('~/.local/bin'),
    ]
    cur = os.environ.get('PATH', '').split(os.pathsep) if os.environ.get('PATH') else []
    add = [d for d in extra if os.path.isdir(d) and d not in cur]
    if add:
        os.environ['PATH'] = os.pathsep.join(cur + add) if cur else os.pathsep.join(add)


def _detached_popen(args):
    from . import proc_job
    with proc_job.detached():
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )


def open_path(target):
    """用系统默认方式打开文件、文件夹或链接。"""
    if not target:
        return
    if IS_WIN:
        os.startfile(target)
        return
    if IS_MAC:
        _detached_popen(['open', str(target)])
        return
    _detached_popen(['xdg-open', str(target)])


def reveal_in_file_manager(path):
    """在系统文件管理器（资源管理器 / Finder）中选中文件或打开所在文件夹。"""
    if not path:
        return
    p = os.path.abspath(str(path))
    if IS_WIN:
        if os.path.exists(p):
            subprocess.Popen(['explorer', '/select,', os.path.normpath(p)])
            return
    elif IS_MAC:
        if os.path.isfile(p):
            _detached_popen(['open', '-R', p])
            return
        if os.path.isdir(p):
            _detached_popen(['open', p])
            return
    parent = p if os.path.isdir(p) else os.path.dirname(p)
    while parent and not os.path.isdir(parent) and os.path.dirname(parent) != parent:
        parent = os.path.dirname(parent)
    if parent and os.path.isdir(parent):
        open_path(parent)


def move_to_trash(path):
    """把本地文件或目录移到 macOS 废纸篓，失败返回 False。"""
    if not IS_MAC or not path or not os.path.exists(path):
        return False
    ap = os.path.abspath(path)
    if os.path.isfile('/usr/bin/trash'):
        try:
            r = subprocess.run(['/usr/bin/trash', ap], capture_output=True, timeout=20)
            if r.returncode == 0 and not os.path.exists(ap):
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        r = subprocess.run(
            ['osascript', '-e', 'on run argv',
             '-e', 'tell application "Finder" to delete POSIX file (item 1 of argv)',
             '-e', 'end run', ap],
            capture_output=True,
            timeout=20,
        )
        return r.returncode == 0 and not os.path.exists(ap)
    except (OSError, subprocess.SubprocessError):
        return False


def play_notify_sound():
    """播放一条轻量提示音（非阻塞）。"""
    if IS_WIN:
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return
        except Exception:  # noqa: BLE001
            pass
    elif IS_MAC:
        sound = '/System/Library/Sounds/Glass.aiff'
        if os.path.isfile(sound):
            try:
                _detached_popen(['afplay', sound])
                return
            except OSError:
                pass
    try:
        from PySide6.QtWidgets import QApplication
        QApplication.beep()
    except Exception:  # noqa: BLE001
        pass


def system_proxy():
    """读取系统代理地址（HTTP/HTTPS 优先，其次 SOCKS/ALL，用于同步给子进程）。"""
    try:
        proxies = urllib.request.getproxies() or {}
    except Exception:  # noqa: BLE001
        return ''
    for key in ('https', 'http'):
        val = (proxies.get(key) or '').strip()
        if val:
            return re.sub(r'^https://', 'http://', val)
    socks = (proxies.get('socks') or '').strip()
    if socks:
        return re.sub(r'^socks4?a?://', 'socks5://', socks)
    return (proxies.get('all') or '').strip()


_ORIG_CERTIFI_WHERE = None
_CA_CACHE_VER = 'v2'


def _base_ca_path():
    global _ORIG_CERTIFI_WHERE
    try:
        import certifi
        if _ORIG_CERTIFI_WHERE is None:
            _ORIG_CERTIFI_WHERE = certifi.where
        p = _ORIG_CERTIFI_WHERE()
        if p and os.path.isfile(p):
            return p
    except Exception:  # noqa: BLE001
        pass
    if os.path.isfile('/private/etc/ssl/cert.pem'):
        return '/private/etc/ssl/cert.pem'
    return ''


def _trusted_cert_entries(admin=False):
    """解析受信任证书列表，只保留明确信任 SSL 或未限定策略的根证书：[(名称, 是否允许过期, 是否被拒绝)]。"""
    args = ['/usr/bin/security', 'dump-trust-settings'] + (['-d'] if admin else [])
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    blocks = re.split(r'(?m)^Cert \d+:\s*', r.stdout)
    out = []
    for blk in blocks[1:]:
        lines = blk.splitlines()
        name = (lines[0] if lines else '').strip()
        if not name:
            continue
        body = '\n'.join(lines[1:])
        parts = re.split(r'(?m)^\s*Trust Setting \d+:\s*$', body)
        if len(parts) <= 1:
            if 'Number of trust settings : 0' in body and 'kSecTrustSettingsResultDeny' not in body:
                out.append((name, False, False))
            continue
        ssl_trusted = False
        ssl_denied = False
        allow_expired = False
        for setting in parts[1:]:
            policy = re.search(r'(?m)^\s*Policy OID\s*:\s*(.+?)\s*$', setting)
            if policy and policy.group(1).strip() != 'SSL':
                continue
            if 'kSecTrustSettingsResultDeny' in setting:
                ssl_denied = True
            else:
                ssl_trusted = True
                if 'CSSMERR_TP_CERT_EXPIRED' in setting:
                    allow_expired = True
        if ssl_denied or ssl_trusted:
            out.append((name, allow_expired, ssl_denied))
    return out


def _subject_matches(subject_line, name):
    # OpenSSL format: "subject= /O=.../CN=..." or "subject=CN = ..., O = ..."
    text = re.sub(r'^subject=\s*', '', subject_line or '').strip()
    if not text:
        return True
    parts = [seg.split('=', 1)[1].strip() for seg in text.split('/') if '=' in seg]
    if not parts:
        parts = [seg.split('=', 1)[1].strip() for seg in text.split(',') if '=' in seg]
    return not parts or name in parts


def _valid_pem(pem, name, allow_expired=False):
    args = ['/usr/bin/openssl', 'x509', '-noout', '-subject']
    if not allow_expired:
        args.extend(['-checkend', '0'])
    try:
        r = subprocess.run(args, input=pem, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return True
    if r.returncode != 0:
        return False
    return _subject_matches(r.stdout.strip(), name)


def _export_pem_certs(name, keychain=None, allow_expired=False):
    args = ['/usr/bin/security', 'find-certificate', '-a', '-c', name, '-p']
    if keychain:
        args.append(keychain)
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    pems = re.findall(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', r.stdout, re.S)
    return [p for p in pems if _valid_pem(p, name, allow_expired=allow_expired)]


def _ca_fingerprint(base):
    paths = [
        base,
        '/Library/Keychains/System.keychain',
        '/Library/Security/Trust Settings/Admin.plist',
        os.path.expanduser('~/Library/Keychains/login.keychain-db'),
        f'/Library/Security/Trust Settings/{os.getuid()}.plist',
    ]
    stats = []
    for p in paths:
        try:
            st = os.stat(p)
            stats.append([p, st.st_mtime_ns, st.st_size])
        except OSError:
            stats.append([p, None, None])
    return {'ver': _CA_CACHE_VER, 'stats': stats}


def _apply_ca_env(bundle):
    os.environ.setdefault('SSL_CERT_FILE', bundle)
    os.environ.setdefault('REQUESTS_CA_BUNDLE', bundle)
    os.environ.setdefault('CURL_CA_BUNDLE', bundle)
    try:
        import certifi
        certifi.where = lambda _b=bundle: _b
    except Exception:  # noqa: BLE001
        pass


def _write_meta(meta_path, payload):
    try:
        tmp = meta_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f)
        os.replace(tmp, meta_path)
    except OSError:
        pass


def ensure_macos_ca_bundle(data_dir):
    """合并基础 CA 与 macOS 钥匙串中受信任的系统/用户 SSL 根证书，带指纹缓存以加速启动。"""
    if not IS_MAC or os.environ.get('SSL_CERT_FILE'):
        return os.environ.get('SSL_CERT_FILE', '')
    base = _base_ca_path()
    if not base:
        return ''
    bundle = os.path.join(data_dir, 'macos-ca-bundle.pem')
    meta_path = os.path.join(data_dir, 'macos-ca-bundle.meta')
    fp = _ca_fingerprint(base)
    try:
        with open(meta_path, encoding='utf-8') as f:
            cached = json.load(f)
        if isinstance(cached, dict) and cached.get('fp') == fp:
            if not cached.get('has_extra'):
                return ''
            if os.path.isfile(bundle):
                _apply_ca_env(bundle)
                return bundle
    except (OSError, ValueError):
        pass

    user_entries = _trusted_cert_entries(admin=False)
    denied = {name for name, _exp, is_denied in user_entries if is_denied}
    extra_pems = []
    seen = set()
    for entries, kc in ((_trusted_cert_entries(admin=True), '/Library/Keychains/System.keychain'), (user_entries, None)):
        for name, allow_expired, is_denied in entries:
            if is_denied or name in denied:
                continue
            for pem in _export_pem_certs(name, kc, allow_expired=allow_expired):
                norm = pem.strip()
                if norm and norm not in seen:
                    seen.add(norm)
                    extra_pems.append(norm)
    if not extra_pems:
        try:
            os.makedirs(data_dir, exist_ok=True)
            _write_meta(meta_path, {'fp': fp, 'has_extra': False})
        except OSError:
            pass
        return ''
    try:
        os.makedirs(data_dir, exist_ok=True)
        with open(base, encoding='utf-8', errors='replace') as f:
            base_text = f.read().rstrip()
        content = base_text + '\n' + '\n'.join(extra_pems) + '\n'
        tmp = bundle + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(content)
        os.replace(tmp, bundle)
        _write_meta(meta_path, {'fp': fp, 'has_extra': True})
    except OSError:
        return ''
    _apply_ca_env(bundle)
    return bundle
