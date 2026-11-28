"""Request Windows' saved extended-display topology once per desktop launch."""

import ctypes
import sys

from PySide6.QtCore import QThread, Signal


def request_extended_desktop():
    if sys.platform != "win32":
        return 0
    # Same topology as Win+P -> Extend. No registry edits or persistent watcher.
    configure = ctypes.windll.user32.SetDisplayConfig
    configure.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
                          ctypes.c_void_p, ctypes.c_uint]
    configure.restype = ctypes.c_long
    return int(configure(0, None, 0, None, 0x80 | 0x04))  # APPLY | TOPOLOGY_EXTEND


class ExtendDisplays(QThread):
    completed = Signal(int)

    def run(self):
        try:
            result = request_extended_desktop()
        except OSError as error:
            result = error.winerror or -1
        self.completed.emit(result)
