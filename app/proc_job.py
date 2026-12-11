"""子进程跟着软件一起退出（Windows Job Object；macOS/Unix Popen 跟踪 + atexit 清理）。"""
import atexit
import ctypes
import os
import signal
import subprocess
import sys
import threading
import weakref
from contextlib import contextmanager
from ctypes import wintypes

_job = None
_posix_installed = False
_local = threading.local()
_tracked = weakref.WeakSet()
_track_lock = threading.Lock()

_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_INFORMATION = 9


class _BasicLimits(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                ('SchedulingClass', wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                                               'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [('BasicLimitInformation', _BasicLimits), ('IoInfo', _IoCounters),
                ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]


def _signal_proc(proc, sig):
    if sys.platform != 'win32':
        try:
            pid = proc.pid
            if os.getpgid(pid) == pid:
                os.killpg(pid, sig)
                return
        except OSError:
            pass
    try:
        if sig == signal.SIGTERM:
            proc.terminate()
        else:
            proc.kill()
    except OSError:
        pass


def terminate_proc(proc, timeout=1.5):
    """结束单个受管子进程及其 POSIX 进程组。"""
    if proc is None or proc.poll() is not None:
        return
    _signal_proc(proc, signal.SIGTERM)
    if proc.poll() is None:
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _signal_proc(proc, signal.SIGKILL)


def terminate_all(timeout=1.5):
    """结束尚未退出的受管子进程及其进程组（macOS/Unix 退出前调用）。"""
    with _track_lock:
        procs = [p for p in list(_tracked) if p.poll() is None]
    for p in procs:
        _signal_proc(p, signal.SIGTERM)
    for p in procs:
        if p.poll() is not None:
            continue
        try:
            p.wait(timeout=max(0.1, timeout / max(1, len(procs))))
        except subprocess.TimeoutExpired:
            _signal_proc(p, signal.SIGKILL)


def install():
    """程序启动时调用一次。"""
    global _job, _posix_installed
    if _job is not None or _posix_installed:
        return True
    if sys.platform != 'win32':
        _posix_installed = True
        original = subprocess.Popen.__init__

        def init(self, *args, **kwargs):
            if (not getattr(_local, 'detached', 0)
                    and 'start_new_session' not in kwargs
                    and 'preexec_fn' not in kwargs
                    and 'process_group' not in kwargs):
                kwargs['start_new_session'] = True
            original(self, *args, **kwargs)
            if getattr(_local, 'detached', 0):
                return
            with _track_lock:
                _tracked.add(self)

        subprocess.Popen.__init__ = init
        atexit.register(terminate_all)
        return True
    try:
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        k32.SetInformationJobObject.restype = wintypes.BOOL
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(job)
            return False
    except (OSError, AttributeError):
        return False
    _job = job          # 句柄一直留到进程结束：进程一没，系统关掉它，Job 里的子进程随之结束

    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        if getattr(_local, 'detached', 0):
            return
        try:
            k32.AssignProcessToJobObject(_job, int(self._handle))
        except Exception:  # noqa: BLE001 - 放不进去就算了，不影响子进程运行
            pass

    subprocess.Popen.__init__ = init
    return True


@contextmanager
def detached():
    """在这个 with 里启动的子进程不进 Job，软件退出后继续运行。"""
    _local.detached = getattr(_local, 'detached', 0) + 1
    try:
        yield
    finally:
        _local.detached -= 1
