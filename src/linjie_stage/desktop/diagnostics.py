"""Bounded health records and a watchdog which does not need the GUI event loop."""

import ctypes
import faulthandler
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4


def process_memory(process=None):
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    *[(name, ctypes.c_size_t) for name in (
                        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                        "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                        "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    handle = process or kernel.GetCurrentProcess()
    get_memory = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    get_memory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if get_memory(handle, ctypes.byref(counters), counters.cb):
        return {"working_set_mib": round(counters.WorkingSetSize / 2**20, 2),
                "private_commit_mib": round(counters.PagefileUsage / 2**20, 2)}
    return {}


def write_minidump(pid, target):
    """Called by the independent watchdog, never by the stalled process."""
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    process = kernel.OpenProcess(0x0400 | 0x0010 | 0x0040, False, pid)
    if not process:
        return {"dump_error": ctypes.get_last_error()}
    dump = ctypes.WinDLL("dbghelp").MiniDumpWriteDump
    dump.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD,
                     ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    dump.restype = wintypes.BOOL
    try:
        with target.open("wb") as file:
            ok = dump(process, pid, msvcrt.get_osfhandle(file.fileno()), 0, None, None, None)
        if not ok:
            target.unlink(missing_ok=True)
            return {"dump_error": ctypes.get_last_error()}
        return {"dump": target.name, "dump_bytes": target.stat().st_size}
    finally:
        kernel.CloseHandle(process)


def run_health_worker(heartbeat):
    """stdlib-only subprocess; continues checking even while Python's GIL is held."""
    from ctypes import wintypes

    initial = json.loads(heartbeat.read_text(encoding="utf-8"))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000 | 0x0400 | 0x0010, False, initial["pid"])
    if not handle:
        return
    logger = logging.getLogger("watchdog")
    logger.setLevel(logging.INFO)
    handler = logging.handlers.RotatingFileHandler(
        heartbeat.parent / "watchdog.log", maxBytes=2**20, backupCount=2, encoding="utf-8")
    logger.addHandler(handler)
    reported = False
    last_record = 0.0
    try:
        while kernel.WaitForSingleObject(handle, 1000) == 258:
            try:
                state = json.loads(heartbeat.read_text(encoding="utf-8"))
                if state.get("closed"):
                    break
                now = time.monotonic()
                age = now - state["monotonic"]
                if now - last_record > 10:
                    logger.info(json.dumps({"time": time.time(), "heartbeat_age_s": age,
                                            **process_memory(handle), "state": state},
                                           ensure_ascii=False))
                    last_record = now
                if age > 12 and not reported:
                    reported = True
                    for old in sorted(heartbeat.parent.glob("hang-*.dmp"),
                                      key=lambda p: p.stat().st_mtime, reverse=True)[2:]:
                        old.unlink(missing_ok=True)
                    target = heartbeat.parent / f"hang-{uuid4().hex}.dmp"
                    result = write_minidump(initial["pid"], target)
                    logger.error(json.dumps({"event": "gui_unresponsive", "age_s": age,
                                             **result}, ensure_ascii=False))
                elif age < 3 and reported:
                    logger.info("GUI recovered")
                    reported = False
            except (OSError, ValueError, KeyError):
                pass
    finally:
        kernel.CloseHandle(handle)
        logger.removeHandler(handler)
        handler.close()


class HealthMonitor:
    def __init__(self, directory, application, started):
        from PySide6.QtCore import QTimer, qVersion

        self.directory = directory / "logs"
        self.directory.mkdir(exist_ok=True)
        for pattern in ("health-*.json", "threads-*.log"):
            for old in sorted(self.directory.glob(pattern),
                              key=lambda p: p.stat().st_mtime, reverse=True)[4:]:
                old.unlink(missing_ok=True)
        token = uuid4().hex
        self.heartbeat = self.directory / f"health-{token}.json"
        self.stacks_path = self.directory / f"threads-{token}.log"
        self.stacks = self.stacks_path.open("ab")
        self.started = started
        self.controller = None
        self.worker = None
        self.closed = False
        self.last_beat = time.monotonic()
        self.max_gap = 0.0
        self.logger = logging.getLogger("desktop")
        self.logger.setLevel(logging.INFO)
        self.handler = logging.handlers.RotatingFileHandler(
            self.directory / "desktop.log", maxBytes=2**20, backupCount=2, encoding="utf-8")
        self.logger.addHandler(self.handler)
        self.mark("health_started", qt=qVersion(), python=sys.version,
                  requested_media_backend=os.getenv("QT_MEDIA_BACKEND", "automatic"),
                  graphics_backend=os.getenv("QSG_RHI_BACKEND", "automatic"),
                  screens=[{"name": s.name(), "geometry": s.geometry().getRect(),
                            "scale": s.devicePixelRatio(), "refresh": s.refreshRate()}
                           for s in application.screens()])
        self.timer = QTimer(application)
        self.timer.timeout.connect(self.beat)
        self.timer.start(1000)
        self.beat()
        args = ["--health-worker", str(self.heartbeat)]
        if not getattr(sys, "frozen", False):
            args.insert(0, str(Path(__file__).resolve().parents[3] / "desktop.py"))
        try:
            self.worker = subprocess.Popen([sys.executable, *args],
                                           creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as error:
            self.mark("watchdog_start_error", error=str(error))

    def mark(self, name, **fields):
        self.logger.info(json.dumps({"event": name, "time": time.time(),
                                     "startup_s": time.monotonic() - self.started, **fields},
                                    ensure_ascii=False))

    def beat(self):
        if self.closed:
            return
        now = time.monotonic()
        self.max_gap = max(self.max_gap, now - self.last_beat)
        self.last_beat = now
        faulthandler.cancel_dump_traceback_later()
        if self.stacks.tell() > 2**20:
            self.stacks.close()
            self.stacks_path.replace(self.stacks_path.with_suffix(".previous.log"))
            self.stacks = self.stacks_path.open("wb")
        faulthandler.dump_traceback_later(8, file=self.stacks, repeat=False)
        state = {"pid": os.getpid(), "monotonic": now, "time": time.time(),
                 "gui_max_gap_s": self.max_gap}
        if self.controller:
            state["playback"] = self.controller.player.diagnostics()
            state["preview"] = self.controller.preview_player.diagnostics()
            state["ppt"] = {"ready": self.controller.ppt.ready,
                             "busy": self.controller.ppt.busy,
                             "hwnd": self.controller.ppt._hwnd}
        try:
            temp = self.heartbeat.with_suffix(".tmp")
            temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.heartbeat)
        except OSError:
            pass

    def close(self):
        if self.closed:
            return
        self.mark("closed", gui_max_gap_s=self.max_gap)
        self.closed = True
        self.timer.stop()
        faulthandler.cancel_dump_traceback_later()
        self.stacks.close()
        try:
            self.heartbeat.write_text('{"closed":true}', encoding="utf-8")
        except OSError:
            pass
        if self.worker and self.worker.poll() is None:
            self.worker.terminate()
            try:
                self.worker.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.worker.kill()
        self.logger.removeHandler(self.handler)
        self.handler.close()
