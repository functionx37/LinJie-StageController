"""Keep the stage window on its chosen display without taking operator focus."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, Qt, QTimer


def prevent_shell_fullscreen(hwnd):
    """A display-sized utility window must not hide the operator's taskbar.

    https://learn.microsoft.com/windows/win32/api/shobjidl_core/
    nf-shobjidl_core-itaskbarlist2-markfullscreenwindow
    """
    if sys.platform == "win32":
        set_prop = ctypes.windll.user32.SetPropW
        set_prop.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE]
        set_prop.restype = wintypes.BOOL
        set_prop(hwnd, "NonRudeHWND", wintypes.HANDLE(1))


class WindowPosition(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("after", wintypes.HWND),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("cx", ctypes.c_int),
        ("cy", ctypes.c_int),
        ("flags", wintypes.UINT),
    ]


class OutputGuard(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.active = False
        self.screen = None
        self.hwnd = 0
        self.bounds = None
        self.timer = QTimer(window)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.ensure_visible)
        self.native = sys.platform == "win32"
        if self.native:
            self.user32 = ctypes.windll.user32
            self.user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            self.user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            self.controls = ctypes.windll.comctl32
            callback_type = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t,
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
                ctypes.c_size_t,
                ctypes.c_size_t,
            )
            self._native_proc = callback_type(self._window_proc)
            self.controls.SetWindowSubclass.argtypes = [
                wintypes.HWND,
                callback_type,
                ctypes.c_size_t,
                ctypes.c_size_t,
            ]
            self.controls.RemoveWindowSubclass.argtypes = [
                wintypes.HWND,
                callback_type,
                ctypes.c_size_t,
            ]
            self.controls.DefSubclassProc.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            self.controls.DefSubclassProc.restype = ctypes.c_ssize_t

    def start(self, screen):
        self.screen = screen
        self.hwnd = int(self.window.winId())
        if self.native:
            self.controls.SetWindowSubclass(self.hwnd, self._native_proc, 2, 0)
            rect = wintypes.RECT()
            if self.user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
                self.bounds = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            # Keep the output opaque while taskbar thumbnails or Show Desktop peek are used.
            value = wintypes.BOOL(True)
            for attribute in (11, 12):  # DWMWA_DISALLOW_PEEK, DWMWA_EXCLUDED_FROM_PEEK
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(self.hwnd), attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
        self.active = True
        self.timer.start()
        self.ensure_visible()

    def prepare(self):
        self.window.setTransientParent(None)
        prevent_shell_fullscreen(int(self.window.winId()))
        # Preserve render resources when the operator window is minimized or
        # Windows temporarily changes exposure during desktop transitions.
        self.window.setPersistentGraphics(True)
        self.window.setPersistentSceneGraph(True)

    def stop(self):
        self.active = False
        if self.native and self.hwnd:
            self.controls.RemoveWindowSubclass(self.hwnd, self._native_proc, 2)
        self.timer.stop()
        self.screen = None
        self.bounds = None

    def ensure_visible(self):
        if not self.active:
            return
        if not self.window.isVisible() or self.window.windowState() == Qt.WindowMinimized:
            self.window.showNormal()
        if self.native:
            import win32con
            import win32gui

            rect = win32gui.GetWindowRect(self.hwnd)
            bounds = (rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1])
            if (win32gui.IsWindowVisible(self.hwnd) and bounds == self.bounds
                    and win32gui.GetWindowLong(self.hwnd, win32con.GWL_EXSTYLE)
                    & win32con.WS_EX_TOPMOST):
                return
            # NOACTIVATE | NOMOVE | NOSIZE | SHOWWINDOW, HWND_TOPMOST.
            self.user32.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x53)
        else:
            self.window.raise_()

    def _window_proc(self, hwnd, message, wparam, lparam, subclass_id, ref_data):
        if not self.active:
            return self.controls.DefSubclassProc(hwnd, message, wparam, lparam)
        if message == 0x0112 and (wparam & 0xFFF0) in (
            0xF000,
            0xF010,
            0xF020,
            0xF030,
            0xF060,
        ):  # WM_SYSCOMMAND: size, move, minimize, maximize, close
            return 0
        if message == 0x0046:  # WM_WINDOWPOSCHANGING
            position = WindowPosition.from_address(lparam)
            # Reject hide/move/resize without turning every shell event into a
            # fresh topmost promotion (which disrupts the shell's taskbar order).
            position.flags = (position.flags & ~0x80) | 0x50
            if not position.flags & 0x04:  # SWP_NOZORDER
                position.after = wintypes.HWND(-1).value
            if self.bounds:
                position.x, position.y, position.cx, position.cy = self.bounds
                position.flags &= ~0x03  # keep the chosen full-screen bounds
        if message == 0x0021:  # WM_MOUSEACTIVATE: ignore stage-screen clicks
            return 4  # MA_NOACTIVATEANDEAT
        return self.controls.DefSubclassProc(hwnd, message, wparam, lparam)

    def close(self):
        self.stop()
