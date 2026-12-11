"""全局快捷键：Windows RegisterHotKey / macOS Carbon RegisterEventHotKey（无需辅助功能权限）。"""
import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODS = {'ctrl': MOD_CONTROL, 'control': MOD_CONTROL, 'alt': MOD_ALT, 'shift': MOD_SHIFT, 'win': MOD_WIN}
HOTKEY_ID = 0xB17E

# macOS HIToolbox/Events.h 键码与修饰位
_MAC_MODS = {
    'cmd': 0x0100, 'command': 0x0100, 'meta': 0x0100, 'win': 0x0100,
    'shift': 0x0200,
    'alt': 0x0800, 'opt': 0x0800, 'option': 0x0800,
    'ctrl': 0x1000, 'control': 0x1000,
}
_MAC_KEYS = {
    'A': 0x00, 'S': 0x01, 'D': 0x02, 'F': 0x03, 'H': 0x04, 'G': 0x05, 'Z': 0x06, 'X': 0x07, 'C': 0x08, 'V': 0x09,
    'B': 0x0B, 'Q': 0x0C, 'W': 0x0D, 'E': 0x0E, 'R': 0x0F, 'Y': 0x10, 'T': 0x11,
    '1': 0x12, '2': 0x13, '3': 0x14, '4': 0x15, '6': 0x16, '5': 0x17, '9': 0x19, '7': 0x1A, '8': 0x1C, '0': 0x1D,
    'O': 0x1F, 'U': 0x20, 'I': 0x22, 'P': 0x23, 'L': 0x25, 'J': 0x26, 'K': 0x28, 'N': 0x2D, 'M': 0x2E,
    'F1': 0x7A, 'F2': 0x78, 'F3': 0x63, 'F4': 0x76, 'F5': 0x60, 'F6': 0x61, 'F7': 0x62, 'F8': 0x64,
    'F9': 0x65, 'F10': 0x6D, 'F11': 0x67, 'F12': 0x6F,
}
_MAC_SIG = 0x4C44484B  # 'LDHK'
_K_EVENT_CLASS_KEYBOARD = 0x6B657962  # 'keyb'
_K_EVENT_HOTKEY_PRESSED = 5
_K_EVENT_PARAM_DIRECT_OBJ = 0x2D2D2D2D  # '----'
_TYPE_EVENT_HOTKEY_ID = 0x686B6964  # 'hkid'
_EVENT_NOT_HANDLED = -9874


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [('signature', ctypes.c_uint32), ('id', ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [('eventClass', ctypes.c_uint32), ('eventKind', ctypes.c_uint32)]


_EVENT_HANDLER_CB = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon_lib = None


def _carbon():
    global _carbon_lib
    if _carbon_lib is not None:
        return _carbon_lib
    c = ctypes.CDLL('/System/Library/Frameworks/Carbon.framework/Carbon')
    c.GetApplicationEventTarget.argtypes = []
    c.GetApplicationEventTarget.restype = ctypes.c_void_p
    c.InstallEventHandler.argtypes = [
        ctypes.c_void_p, _EVENT_HANDLER_CB, ctypes.c_uint32, ctypes.POINTER(_EventTypeSpec),
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ]
    c.InstallEventHandler.restype = ctypes.c_int32
    c.RemoveEventHandler.argtypes = [ctypes.c_void_p]
    c.RemoveEventHandler.restype = ctypes.c_int32
    c.RegisterEventHotKey.argtypes = [
        ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
    ]
    c.RegisterEventHotKey.restype = ctypes.c_int32
    c.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
    c.UnregisterEventHotKey.restype = ctypes.c_int32
    c.GetEventParameter.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p,
    ]
    c.GetEventParameter.restype = ctypes.c_int32
    _carbon_lib = c
    return c


def parse(seq):
    """'Ctrl+Alt+D' → (修饰键, 虚拟键码)；格式不对返回 None。"""
    parts = [p.strip().lower() for p in (seq or '').replace(' ', '').split('+') if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MODS:
            return None
        mods |= _MODS[p]
    key = parts[-1].upper()
    if len(key) == 1 and (key.isalpha() or key.isdigit()):
        vk = ord(key)
    elif key.startswith('F') and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    if not mods & (MOD_CONTROL | MOD_ALT | MOD_WIN):
        return None          # 至少要有 Ctrl / Alt / Win，避免和普通打字冲突
    return mods, vk


def parse_mac(seq):
    """'Ctrl+Alt+D' / 'Cmd+Shift+D' → (Carbon 修饰位, macOS 虚拟键码)；格式不对返回 None。"""
    parts = [p.strip().lower() for p in (seq or '').replace(' ', '').split('+') if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MAC_MODS:
            return None
        mods |= _MAC_MODS[p]
    vk = _MAC_KEYS.get(parts[-1].upper())
    if vk is None:
        return None
    if not mods & (0x0100 | 0x0800 | 0x1000):  # 至少包含 Cmd / Option / Ctrl
        return None
    return mods, vk


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, emitter):
        super().__init__()
        self.emitter = emitter

    def nativeEventFilter(self, event_type, message):
        if event_type in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.emitter.activated.emit()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    activated = Signal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.current = ''
        self._filter = None
        self._mac_hotkey_ref = None
        self._mac_handler_ref = None
        self._mac_cb = None
        if sys.platform == 'win32':
            self._filter = _Filter(self)
            app.installNativeEventFilter(self._filter)
        elif sys.platform == 'darwin':
            self._install_mac_handler()

    def _install_mac_handler(self):
        try:
            c = _carbon()
            spec = _EventTypeSpec(_K_EVENT_CLASS_KEYBOARD, _K_EVENT_HOTKEY_PRESSED)

            def handler(_next_ref, event_ref, _user_data):
                hk = _EventHotKeyID()
                rc = c.GetEventParameter(
                    event_ref, _K_EVENT_PARAM_DIRECT_OBJ, _TYPE_EVENT_HOTKEY_ID,
                    None, ctypes.sizeof(hk), None, ctypes.byref(hk),
                )
                if rc == 0 and hk.signature == _MAC_SIG and hk.id == 1:
                    QTimer.singleShot(0, self.activated.emit)
                    return 0
                return _EVENT_NOT_HANDLED

            cb = _EVENT_HANDLER_CB(handler)
            href = ctypes.c_void_p()
            st = c.InstallEventHandler(
                c.GetApplicationEventTarget(), cb, 1, ctypes.byref(spec), None, ctypes.byref(href),
            )
            if st == 0 and href.value:
                self._mac_cb = cb
                self._mac_handler_ref = href
        except Exception:  # noqa: BLE001
            self._mac_cb = None
            self._mac_handler_ref = None

    def register(self, seq):
        """注册（会先取消旧的）。返回 True / False（快捷键格式不对或已被其它程序占用）。"""
        self.unregister()
        if not seq:
            return False
        if sys.platform == 'win32':
            parsed = parse(seq)
            if not parsed:
                return False
            mods, vk = parsed
            if ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk):
                self.current = seq
                return True
            return False
        if sys.platform == 'darwin':
            parsed = parse_mac(seq)
            if not parsed or not self._mac_handler_ref:
                return False
            mods, vk = parsed
            try:
                c = _carbon()
                ref = ctypes.c_void_p()
                st = c.RegisterEventHotKey(
                    vk, mods, _EventHotKeyID(_MAC_SIG, 1),
                    c.GetApplicationEventTarget(), 0, ctypes.byref(ref),
                )
                if st == 0 and ref.value:
                    self._mac_hotkey_ref = ref
                    self.current = seq
                    return True
            except Exception:  # noqa: BLE001
                pass
            return False
        return False

    def unregister(self):
        if sys.platform == 'win32' and self.current:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        elif sys.platform == 'darwin' and self._mac_hotkey_ref:
            try:
                _carbon().UnregisterEventHotKey(self._mac_hotkey_ref)
            except Exception:  # noqa: BLE001
                pass
            self._mac_hotkey_ref = None
        self.current = ''

    def cleanup(self):
        self.unregister()
        if sys.platform == 'darwin' and self._mac_handler_ref:
            try:
                _carbon().RemoveEventHandler(self._mac_handler_ref)
            except Exception:  # noqa: BLE001
                pass
            self._mac_handler_ref = None
            self._mac_cb = None
