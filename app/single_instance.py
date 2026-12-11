"""单实例锁及唤醒通知（Windows Mutex + Event；macOS/Unix flock + Unix Socket）。"""
import ctypes
import hashlib
import os
import socket
import sys
import threading
import time
from ctypes import wintypes


def default_name():
    """锁的名字跟着数据目录走：同一份数据只能开一个软件。"""
    from .config import DATA
    base = 'VideoDownloader.App'
    if sys.platform != 'win32':
        digest = hashlib.sha1(os.path.abspath(DATA).encode('utf-8')).hexdigest()[:12]
        return f'linkdownloader-{digest}'
    try:
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x001a, None, 0, buf)       # CSIDL_APPDATA
        standard = os.path.join(buf.value, 'VideoDownloader')
    except Exception:  # noqa: BLE001
        return base
    if not buf.value or os.path.normcase(os.path.abspath(DATA)) == os.path.normcase(os.path.abspath(standard)):
        return base
    return base + '.' + hashlib.sha1(os.path.normcase(os.path.abspath(DATA)).encode('utf-8')).hexdigest()[:12]


class SingleInstance:
    def __init__(self, name=None):
        name = name or default_name()
        self._mutex = self._event = None
        self._lock_fd = None
        self._sock = None
        self._sock_path = None
        self._stop_srv = threading.Event()
        self._activate_flag = threading.Event()
        self.primary = True
        if sys.platform != 'win32':
            self._init_posix(name)
            return
        self._kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        for name_, args, result in (
            ('CreateMutexW', [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
            ('CreateEventW', [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
            ('WaitForSingleObject', [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            ('SetEvent', [wintypes.HANDLE], wintypes.BOOL),
            ('ReleaseMutex', [wintypes.HANDLE], wintypes.BOOL),
            ('CloseHandle', [wintypes.HANDLE], wintypes.BOOL),
        ):
            fn = getattr(self._kernel, name_)
            fn.argtypes, fn.restype = args, result
        try:
            # 先创建通知事件，保证主进程尚在初始化时也不会丢失唤醒请求。
            self._event = self._kernel.CreateEventW(None, False, False, 'Local\\' + name + '.Activate')
            if not self._event:
                raise ctypes.WinError(ctypes.get_last_error())
            self._mutex = self._kernel.CreateMutexW(None, False, 'Local\\' + name + '.Mutex')
            if not self._mutex:
                raise ctypes.WinError(ctypes.get_last_error())
            result = self._kernel.WaitForSingleObject(self._mutex, 0)
            if result == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            self.primary = result in (0, 0x80)  # 获得锁，或上一个进程异常退出
            if not self.primary:
                ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
                if not self._kernel.SetEvent(self._event):
                    raise ctypes.WinError(ctypes.get_last_error())
        except Exception:
            self.close()
            raise

    def _init_posix(self, name):
        import fcntl
        from .config import DATA
        os.makedirs(DATA, exist_ok=True)
        digest = hashlib.sha1(name.encode('utf-8')).hexdigest()[:12]
        lock_file = os.path.join(DATA, f'.instance-{digest}.lock')
        # macOS AF_UNIX 路径最长 104 字节，按 UID 分隔放在 /tmp 短路径下，并限制为仅当前用户可读写
        self._sock_path = f'/tmp/linkdownloader-{os.getuid()}-{digest}.sock'
        self._lock_fd = open(lock_file, 'a+', encoding='utf-8')
        try:
            fcntl.flock(self._lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.primary = False
            self._lock_fd.close()
            self._lock_fd = None
            self._notify_existing()
            return
        try:
            if os.path.exists(self._sock_path):
                os.unlink(self._sock_path)
        except OSError:
            pass
        try:
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old_umask = os.umask(0o177)
            try:
                srv.bind(self._sock_path)
            finally:
                os.umask(old_umask)
            try:
                os.chmod(self._sock_path, 0o600)
            except OSError:
                pass
            srv.listen(4)
            srv.settimeout(0.5)
            self._sock = srv
            threading.Thread(target=self._serve_posix, daemon=True, name='single-instance').start()
        except OSError:
            pass

    def _notify_existing(self):
        for _ in range(5):
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
                    cli.settimeout(0.5)
                    cli.connect(self._sock_path)
                    cli.sendall(b'ACTIVATE')
                return
            except OSError:
                time.sleep(0.1)

    def _serve_posix(self):
        while not self._stop_srv.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                data = conn.recv(64)
                if data and b'ACTIVATE' in data:
                    self._activate_flag.set()
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def activation_requested(self):
        if sys.platform != 'win32':
            if self._activate_flag.is_set():
                self._activate_flag.clear()
                return True
            return False
        return bool(self._event and self._kernel.WaitForSingleObject(self._event, 0) == 0)

    def close(self):
        self._stop_srv.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._sock_path and self.primary:
            try:
                if os.path.exists(self._sock_path):
                    os.unlink(self._sock_path)
            except OSError:
                pass
        if self._lock_fd is not None:
            try:
                import fcntl
                fcntl.flock(self._lock_fd.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                self._lock_fd.close()
            except OSError:
                pass
            self._lock_fd = None
        if self._mutex:
            if self.primary:
                self._kernel.ReleaseMutex(self._mutex)
            self._kernel.CloseHandle(self._mutex)
            self._mutex = None
        if self._event:
            self._kernel.CloseHandle(self._event)
            self._event = None
