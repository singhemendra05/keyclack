"""Windows keyboard listening, on one background thread with its own
message loop:

* a low-level keyboard hook, installed ONLY while sounds are ON and removed
  when they are OFF. It passes the key code to a callback and lets every key
  through untouched. It never records or saves anything.
* an optional global hotkey (RegisterHotKey) to switch ON/OFF. This does not
  listen to other keys; Windows just tells us when that one combo is pressed.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_HOTKEY, WM_QUIT, WM_APP = 0x312, 0x12, 0x8000
CMD_HOOK_ON, CMD_HOOK_OFF, CMD_HOTKEY_ON, CMD_HOTKEY_OFF = WM_APP + 1, WM_APP + 2, WM_APP + 3, WM_APP + 4
LLKHF_INJECTED = 0x10
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
HOTKEY_ID = 0x4B43
HOTKEY_VK = ord("K")
HOTKEY_TEXT = "Ctrl+Alt+K"

LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class KeyListener:
    """on_key(vk, is_down) is called on the listener thread; keep it fast.
    on_hotkey() is called when Ctrl+Alt+K is pressed.
    on_hotkey_result(ok) reports whether the hotkey could be registered."""

    def __init__(self, on_key, on_hotkey, on_hotkey_result=None):
        self.on_key = on_key
        self.on_hotkey = on_hotkey
        self.on_hotkey_result = on_hotkey_result or (lambda ok: None)
        self.hook = None
        self.hotkey = False
        self._proc = HOOKPROC(self._hook_proc)   # keep a reference
        self._tid = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="keyclack-keys", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    # ---------------------------------------------------------- public (any thread)
    def set_listening(self, on):
        self._post(CMD_HOOK_ON if on else CMD_HOOK_OFF)

    def set_hotkey(self, on):
        self._post(CMD_HOTKEY_ON if on else CMD_HOTKEY_OFF)

    def stop(self):
        self._post(WM_QUIT)
        self._thread.join(2)

    def _post(self, msg):
        if self._tid:
            user32.PostThreadMessageW(self._tid, msg, 0, 0)

    # ---------------------------------------------------------- listener thread
    def _hook_proc(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not info.flags & LLKHF_INJECTED:          # real key presses only
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        self.on_key(info.vkCode, True)
                    elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                        self.on_key(info.vkCode, False)
        except Exception:
            pass                                              # never block typing
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # create the queue
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            m = msg.message
            if m == CMD_HOOK_ON and not self.hook:
                self.hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc,
                                                     kernel32.GetModuleHandleW(None), 0)
            elif m == CMD_HOOK_OFF and self.hook:
                user32.UnhookWindowsHookEx(self.hook)
                self.hook = None
            elif m == CMD_HOTKEY_ON and not self.hotkey:
                self.hotkey = bool(user32.RegisterHotKey(None, HOTKEY_ID,
                                                         MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, HOTKEY_VK))
                self.on_hotkey_result(self.hotkey)
            elif m == CMD_HOTKEY_OFF and self.hotkey:
                user32.UnregisterHotKey(None, HOTKEY_ID)
                self.hotkey = False
            elif m == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                try:
                    self.on_hotkey()
                except Exception:
                    pass
        if self.hook:
            user32.UnhookWindowsHookEx(self.hook)
            self.hook = None
        if self.hotkey:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.hotkey = False
