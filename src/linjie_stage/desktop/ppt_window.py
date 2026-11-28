"""Install an owned-show-only native hook before PowerPoint's Run() call."""

import ctypes
from pathlib import Path


class ShowWindowGuard:
    def __init__(self, token, aspect):
        import win32api
        import win32gui
        import win32process

        self.intercepted = 0
        self.started = False
        self.library = ctypes.WinDLL(str(Path(__file__).parent / "assets/ppt_window_guard64.dll"))
        self.library.InstallGuard.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p,
                                             ctypes.c_int, ctypes.c_int,
                                             ctypes.c_int, ctypes.c_int]
        self.library.InstallGuard.restype = ctypes.c_int
        self.library.RemoveGuard.argtypes = []
        self.library.RemoveGuard.restype = ctypes.c_long
        # Office's hidden HWND member is unavailable in some builds. Enumerate
        # its sole STA UI thread. The guard is armed only around our synchronous
        # Run(): existing windows are never adopted, and the first new untitled
        # screenClass is parked before Office assigns the presentation title.
        self.threads = set()
        def collect(hwnd, _):
            if win32gui.GetClassName(hwnd) == "PPTFrameClass":
                self.threads.add(win32process.GetWindowThreadProcessId(hwnd)[0])
        win32gui.EnumWindows(collect, None)
        if not self.threads:
            raise OSError("无法找到 PowerPoint UI 线程")
        if len(self.threads) != 1:
            raise OSError("存在多个 PowerPoint UI 线程，无法唯一保护本次放映")
        self.bounds = (win32api.GetSystemMetrics(76) - 1920 - 100,
                       win32api.GetSystemMetrics(77), 1920, round(1920 / aspect))
        self.token = token

    def __enter__(self):
        for thread in self.threads:
            if not self.library.InstallGuard(thread, self.token, *self.bounds):
                self.library.RemoveGuard()
                raise OSError("无法安装 PPT 首次显示保护")
        self.started = True
        return self

    def __exit__(self, *_args):
        if self.started:
            self.callbacks = self.library.CallbackCount()
            self.screen_callbacks = self.library.ScreenCallbackCount()
            self.shows = self.library.ShowCount()
            self.violations = self.library.VisibleViolationCount()
            self.intercepted = self.library.RemoveGuard()
            self.started = False

    def close(self):
        if self.started:
            self.__exit__()
