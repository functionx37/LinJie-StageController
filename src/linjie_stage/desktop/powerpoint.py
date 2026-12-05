"""Non-blocking PowerPoint bridge and one shared live video source for both surfaces."""

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QEventLoop,
    QObject,
    QProcess,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .process import wait_for_process


class SlideRows(QAbstractListModel):
    """Update thumbnails in place without resetting the sidebar's scroll position."""

    role = Qt.UserRole + 1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def roleNames(self):
        return {self.role: b"slide"}

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def data(self, index, role):
        if role == self.role and index.isValid() and 0 <= index.row() < len(self.rows):
            return self.rows[index.row()]
        return None

    def replace(self, rows):
        if [r["id"] for r in rows] == [r["id"] for r in self.rows]:
            self.rows = [{**r, "thumbnail": r["thumbnail"] or self.rows[i]["thumbnail"]}
                         for i, r in enumerate(rows)]
            if rows:
                self.dataChanged.emit(self.index(0), self.index(len(rows) - 1), [self.role])
        else:
            self.beginResetModel()
            self.rows = rows[:]
            self.endResetModel()

    def update(self, row):
        for index, existing in enumerate(self.rows):
            if existing["id"] == row["id"]:
                self.rows[index] = row
                self.dataChanged.emit(self.index(index), self.index(index), [self.role])
                break


class PowerPoint(QObject):
    changed = Signal()
    shown = Signal()
    ended = Signal()
    failed = Signal(str)
    updated = Signal()

    def __init__(self, directory: Path, parent=None):
        super().__init__(parent)
        self.directory = directory
        self.path = ""
        self.rows = []
        self._slide_model = SlideRows(self)
        self.index = self.click = 0
        self.aspect = 16 / 9
        self.busy = self.ready = False
        self.generation = 0
        self._pending_show = False
        self._show_ack = False
        self._need_park = False
        self._closing = False
        self._reloading = False
        self._last_message = 0
        self._capture_started_at = 0
        self._hwnd = 0
        self._native_state = {}
        self.media = []
        self.startup_events = []
        self.worker_output = ""
        self._active = False
        self._commands = []
        self._buffer = b""
        self._capture = self._capture_control = None
        self._capture_generation = 0
        self._latest = None
        self._frame_lock = threading.Lock()
        self._frame = QVideoFrame()
        self._sinks = []
        self.socket = None
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._connected)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._worker_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.frame_timer = QTimer(self)
        self.frame_timer.setInterval(33)
        self.frame_timer.timeout.connect(self._publish_frame)
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(1000)
        self.watchdog.timeout.connect(self._health)

    @Property(QObject, constant=True)
    def slideModel(self):
        return self._slide_model

    def _start(self):
        if self.process.state() != QProcess.NotRunning:
            return
        self._closing = False
        name = "linjie-ppt-" + uuid4().hex
        if not self.server.listen(name):
            self._fail("无法创建 PowerPoint 本机连接")
            return
        args = ["--ppt-worker", name, "--data-dir", str(self.directory)]
        if not getattr(sys, "frozen", False):
            args.insert(0, str(Path(__file__).resolve().parents[3] / "desktop.py"))
        self._last_message = time.monotonic()
        self.process.start(sys.executable, args)
        self.watchdog.start()

    def _worker_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self.worker_output = (self.worker_output + text)[-6000:]
        logging.getLogger("desktop").info("PPT worker: %s", text[-6000:])

    def _connected(self):
        if self.socket is not None:
            self.server.nextPendingConnection().abort()
            return
        self.socket = self.server.nextPendingConnection()
        self.socket.readyRead.connect(self._read)
        self.socket.disconnected.connect(self._disconnected)
        pending, self._commands = self._commands, []
        for message in pending:
            self._send(message)

    def _send(self, message):
        if self.socket is not None and self.socket.state() == QLocalSocket.ConnectedState:
            self.socket.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
            self.socket.flush()
        else:
            self._commands.append(message)
            self._start()

    def load(self, path, *, show=False, slide=0):
        if show:
            self._active = True
        # A warmed session already has a renderable frame. Normal return to PPT
        # is a local surface switch, not an Office open/acknowledgement round trip.
        same_path = bool(path) and (
            path == self.path
            or os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.path)
        )
        if same_path and self.ready and not self._reloading:
            if not show:
                return True
            if not slide:
                self.busy = self._pending_show = False
                self._send({"action": "active", "value": True})
                self.changed.emit()
                self.shown.emit()
                return True
        if sys.platform != "win32":
            self._fail("PPT 放映需要 Windows 和 Microsoft PowerPoint")
            return False
        if not path or not Path(path).is_file():
            self._fail("请先在编排页选择有效的主幻灯片 PPT")
            return False
        path = str(Path(path).resolve())
        if path != self.path:
            self.generation += 1
            self.path = path
            self.rows = []
            self.media = []
            self._slide_model.replace([])
            self.ready = False
            # Keep the old renderer alive until the worker closes its document.
            self._reloading = True
            self._capture_generation += 1
        self.busy = not self.ready
        if show:
            self._pending_show = True
            self._show_ack = False
        self.changed.emit()
        self._send({"action": "open", "path": path, "generation": self.generation,
                    "show": show, "slide": slide})
        return True

    def set_active(self, active):
        self._active = bool(active)
        if not active:
            self._pending_show = False
            self.busy = False
            self.changed.emit()
        if self.process.state() != QProcess.NotRunning:
            self._send({"action": "active", "value": active})

    def navigate(self, delta):
        if self.ready and self._hwnd:
            if delta < 0:
                # Key messages to an unfocused speaker window are ignored while
                # an embedded media player owns input. The STA view handles both
                # reversing the current build and returning to the previous page.
                self._send({"action": "previous"})
                return
            # Resolve the final build against Office's current state, not the
            # half-second-old preview state. Keep ordinary animation input native.
            if delta > 0 and self.rows and self.index == len(self.rows):
                self._send({"action": "next"})
                return
            import win32con
            import win32gui

            # Native input stays responsive even while the STA worker exports
            # thumbnails/snapshots. Office owns interruption of running builds.
            try:
                if delta > 0:
                    win32gui.PostMessage(self._hwnd, win32con.WM_LBUTTONDOWN, 1, 0)
                    win32gui.PostMessage(self._hwnd, win32con.WM_LBUTTONUP, 0, 0)
            except win32gui.error as error:
                self._fail("PowerPoint 放映窗口无法接收操作：" + str(error)[:160])

    def _read(self):
        self._buffer += bytes(self.socket.readAll())
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self._last_message = time.monotonic()
            if message.get("generation") != self.generation:
                continue
            kind = message["type"]
            if kind == "startup":
                self.startup_events = (self.startup_events + [message])[-20:]
                logging.getLogger("desktop").info("PPT startup: %s", message)
            elif kind == "slides":
                if self._reloading:
                    self._stop_capture()
                    self._reloading = False
                self.rows = message["rows"]
                self._slide_model.replace(self.rows)
                self.aspect = message["aspect"]
                self.busy = not self.ready
            elif kind == "thumbnail":
                row = message["row"]
                self.rows = [row if r["id"] == row["id"] else r for r in self.rows]
                self._slide_model.update(row)
            elif kind == "state":
                self._native_state = message
                self.index, self.click = message["index"], message["click"]
                self.media = message.get("mediaControls", [])
            elif kind == "window":
                self._reloading = False
                self._stop_capture()
                self._need_park = True
                hwnd = message["hwnd"]
                self._hwnd = hwnd
                token = self._capture_generation
                QTimer.singleShot(180, lambda hwnd=hwnd, token=token:
                                  self._start_capture_if_current(hwnd, token))
            elif kind == "shown":
                self._show_ack = True
                self._maybe_shown()
            elif kind == "ended":
                self.ended.emit()
            elif kind == "error":
                self._fail(message["message"])
            elif kind == "updated":
                self.busy = False
                self.updated.emit()
            elif kind == "reloading":
                self.busy = True
                self.ready = False
                self._reloading = True
                self.media = []
            self.changed.emit()

    def _start_capture_if_current(self, hwnd, token):
        if token == self._capture_generation and not self._closing:
            self._start_capture(hwnd)

    def control_media(self, slide_id, shape_id, operation, value=0):
        if self.ready and self._active and operation in {"play", "pause", "seek", "volume"}:
            self._send({"action": "media", "slideId": slide_id, "id": shape_id,
                        "operation": operation, "value": value})

    def _start_capture(self, hwnd):
        self._stop_capture()
        token = self._capture_generation
        try:
            from windows_capture import WindowsCapture

            capture = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=hwnd)
            last_frame = 0.0

            @capture.event
            def on_frame_arrived(frame, capture_control):
                nonlocal last_frame
                now = time.monotonic()
                interval = 1 / 30 if self._active or not self.ready else 1
                if now - last_frame < interval or token != self._capture_generation:
                    return
                last_frame = now
                # D3D row pitch can exceed width * 4; QImage requires a contiguous buffer.
                array = frame.frame_buffer.copy()
                picture = QImage(array.data, frame.width, frame.height,
                                 array.strides[0], QImage.Format_RGB32).copy()
                with self._frame_lock:
                    self._latest = picture

            @capture.event
            def on_closed():
                pass

            self._capture = capture
            self._capture_control = capture.start_free_threaded()
            self._capture_started_at = time.monotonic()
            self.frame_timer.start()
        except Exception as error:
            self._fail("无法获取 PowerPoint 放映画面：" + str(error)[:180])
            self.set_active(False)

    def _publish_frame(self):
        if self._closing or self._reloading:
            return
        if self._capture_control is not None and self._capture_control.is_finished():
            control = self._capture_control
            self._capture_control = None
            self._stop_capture()
            try:
                control.wait()
            except Exception as error:
                self._fail("PowerPoint 画面捕获已停止：" + str(error)[:180])
            else:
                self._fail("PowerPoint 放映窗口已关闭，请重新切换至 PPT")
            return
        with self._frame_lock:
            picture, self._latest = self._latest, None
        if picture is None:
            if not self.ready and time.monotonic() - self._capture_started_at > 10:
                self._stop_capture()
                self._fail("PowerPoint 没有输出放映画面，请检查放映窗口后重试")
            return
        first = not self.ready
        self._frame = QVideoFrame(picture)
        if self._need_park:
            self._need_park = False
            self._send({"action": "park"})
        self.ready = True
        if not self._pending_show:
            was_busy = self.busy
            self.busy = False
            if was_busy:
                self.changed.emit()
        if self._active or first:
            for sink in self._sinks[:]:
                sink.setVideoFrame(self._frame)
        self._maybe_shown()

    def _maybe_shown(self):
        if self._pending_show and self._show_ack and self.ready:
            self._pending_show = False
            self.busy = False
            self.changed.emit()
            self.shown.emit()

    @Slot(QObject)
    def attachSink(self, sink):
        if sink not in self._sinks:
            self._sinks.append(sink)
        if self._frame.isValid():
            sink.setVideoFrame(self._frame)

    @Slot(QObject)
    def detachSink(self, sink):
        if sink in self._sinks:
            self._sinks.remove(sink)

    def _stop_capture(self):
        self.frame_timer.stop()
        self._capture_generation += 1
        if self._capture_control is not None:
            try:
                self._capture_control.stop()
            except Exception:
                pass
        self._capture_control = self._capture = None
        with self._frame_lock:
            self._latest = None
        self.ready = False

    def _health(self):
        if time.monotonic() - self._last_message > 35:
            self._stop_capture()
            self._fail("PowerPoint 响应超时，请检查文件或关闭提示窗口后重试")
            self._stop_worker()

    def _fail(self, message):
        logging.getLogger("desktop").warning("PPT failure: %s", message)
        if self._reloading:
            self._reloading = False
            self._stop_capture()
        self.busy = self._pending_show = False
        self.changed.emit()
        self.failed.emit(message)

    def _process_error(self, error):
        if error == QProcess.FailedToStart:
            self._fail("无法启动 PowerPoint 放映服务")

    def _disconnected(self):
        if not self._closing:
            self._fail("PowerPoint 放映连接已断开，请重新切换至 PPT")
        if self.socket is not None:
            self.socket.deleteLater()
            self.socket = None

    def _finished(self, code, status):
        self.watchdog.stop()
        self.server.close()
        if self.socket is not None:
            self.socket.abort()
            if self.socket is not None:
                self.socket.deleteLater()
                self.socket = None
        self._buffer = b""
        self._commands.clear()
        self._stop_capture()
        if not self._closing:
            self._fail("PowerPoint 放映服务已退出，请检查 PowerPoint 后重试")

    def _stop_worker(self):
        self._closing = True
        self.watchdog.stop()
        if self.socket is not None:
            self._send({"action": "close"})
            # Flush the named-pipe write before blocking on the worker. On Windows
            # flush() alone can leave an overlapped write waiting for the Qt loop.
            if self.socket.bytesToWrite():
                self.socket.waitForBytesWritten(1000)
        if self.process.state() != QProcess.NotRunning:
            # Keep the GUI/STA message pump alive while Office tears down its show.
            # A blocking process wait can prevent Office from completing Close.
            loop = QEventLoop()
            timeout = QTimer()
            timeout.setSingleShot(True)
            timeout.timeout.connect(loop.quit)
            self.process.finished.connect(loop.quit)
            timeout.start(8000)
            loop.exec(QEventLoop.ExcludeUserInputEvents)
            timeout.stop()
            self.process.finished.disconnect(loop.quit)
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            wait_for_process(self.process, 1000)
        self.server.close()

    def close(self):
        # Keep WGC attached until the native show has exited. Detaching it first
        # can stall Office's off-screen video renderer during COM teardown.
        self._stop_worker()
        self._stop_capture()
