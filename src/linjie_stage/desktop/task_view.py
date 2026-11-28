"""Temporarily block Win+Tab while a live stage output is enabled."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal


class KeyboardEvent(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class TaskViewGuard(QObject):
    blocked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hook = None
        self._tab_blocked = False
        self.native = sys.platform == "win32"
        if not self.native:
            return
        self.api = ctypes.windll.user32
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int,
                                          wintypes.WPARAM, wintypes.LPARAM)
        self._callback = callback_type(self._keyboard)
        self.api.SetWindowsHookExW.argtypes = [ctypes.c_int, callback_type,
                                             wintypes.HINSTANCE, wintypes.DWORD]
        self.api.SetWindowsHookExW.restype = wintypes.HHOOK
        self.api.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int,
                                           wintypes.WPARAM, wintypes.LPARAM]
        self.api.CallNextHookEx.restype = ctypes.c_ssize_t
        self.api.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        self.api.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.api.GetAsyncKeyState.restype = ctypes.c_short
        self.api.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE,
                                        wintypes.DWORD, ctypes.c_size_t]

    def start(self):
        if not self.native or self.hook:
            return True
        kernel = ctypes.windll.kernel32
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel.GetModuleHandleW.restype = wintypes.HMODULE
        self.hook = self.api.SetWindowsHookExW(13, self._callback,
                                             kernel.GetModuleHandleW(None), 0)
        return bool(self.hook)

    def stop(self):
        if self.hook:
            self.api.UnhookWindowsHookEx(self.hook)
            self.hook = None
        self._tab_blocked = False

    def _keyboard(self, code, message, address):
        if code >= 0 and self.hook:
            event = KeyboardEvent.from_address(address)
            if event.vk == 0x09:  # Tab; Alt+Tab and ordinary Tab pass through.
                down = message in (0x100, 0x104)
                windows = (self.api.GetAsyncKeyState(0x5B) < 0
                           or self.api.GetAsyncKeyState(0x5C) < 0)
                if down and windows:
                    if not self._tab_blocked:
                        # Mask the Windows-key release so it does not open Start
                        # after we swallowed its Tab chord. VK_E8 is unassigned.
                        self.api.keybd_event(0xE8, 0, 0, 0)
                        self.api.keybd_event(0xE8, 0, 2, 0)
                        self.blocked.emit()
                    self._tab_blocked = True
                    return 1
                if not down and self._tab_blocked:
                    self._tab_blocked = False
                    return 1
        return self.api.CallNextHookEx(self.hook, code, message, address)
