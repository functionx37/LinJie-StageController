"""Paint newly exposed control-window pixels while Qt resizes its swap chain."""

import ctypes
from ctypes import wintypes

from PySide6.QtGui import QWindow


def install_window_appearance(window: QWindow):
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    controls = ctypes.windll.comctl32
    callback_type = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        ctypes.c_size_t,
        ctypes.c_size_t,
    )
    controls.SetWindowSubclass.argtypes = [
        wintypes.HWND,
        callback_type,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    controls.DefSubclassProc.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    controls.DefSubclassProc.restype = ctypes.c_ssize_t
    user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
    gdi32.GetStockObject.restype = wintypes.HANDLE
    gdi32.SetDCBrushColor.argtypes = [wintypes.HDC, wintypes.COLORREF]

    def colorref(color):
        return color.red() | (color.green() << 8) | (color.blue() << 16)

    rgb = colorref(window.color())
    brush = gdi32.GetStockObject(18)  # DC_BRUSH is owned by Windows.
    hwnd = wintypes.HWND(window.winId())
    # Optional colors on Windows 11. Windows owns the frame, corners and Snap controls.
    for attribute, name in ((35, "captionColor"), (36, "captionTextColor")):
        color = wintypes.COLORREF(colorref(window.property(name)))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, attribute, ctypes.byref(color), ctypes.sizeof(color)
        )

    @callback_type
    def paint(hwnd, message, wparam, lparam, subclass_id, ref_data):
        if message == 0x0014 and wparam:  # WM_ERASEBKGND, DC clipped to the update region
            rect = wintypes.RECT()
            user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            previous = gdi32.SetDCBrushColor(wparam, rgb)
            painted = user32.FillRect(wparam, ctypes.byref(rect), brush)
            gdi32.SetDCBrushColor(wparam, previous)
            if painted:
                return 1
        return controls.DefSubclassProc(hwnd, message, wparam, lparam)

    if controls.SetWindowSubclass(hwnd, paint, 1, 0):
        # The HWND belongs to this QWindow. Keep its callback alive through destruction.
        window._resize_background_proc = paint
