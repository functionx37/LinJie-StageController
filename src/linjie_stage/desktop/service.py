"""Qt 侧非阻塞 IPC 客户端，管理 NoneBot 进程和事件订阅。"""

import json
import secrets
import socket
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

from .process import wait_for_process
from .settings import Settings


class InteractionClient(QObject):
    event = Signal(dict)
    status = Signal(str)
    rafflesChanged = Signal(list)
    error = Signal(str)

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.network = QNetworkAccessManager(self)
        self.process = QProcess(self)
        self.diagnostics = ""
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.errorOccurred.connect(self._process_error)
        self.process.finished.connect(self._finished)
        self.ws = QWebSocket()
        self.ws.connected.connect(self._authenticate)
        self.ws.textMessageReceived.connect(self._message)
        self.ws.disconnected.connect(self._reconnect)
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self._health)
        self.auto_timer = QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(self._stop_auto_attempt)
        self.auto_attempt = False
        self.port = 0
        self.token = ""
        self.enabled = False
        self.closing = False
        self.restarting = False
        self.waiting = False
        self.polls = 0
        self.ready = False
        self._raffle_refresh = 0
        self._pending_start = None

    def _read_output(self):
        self.diagnostics = (
            self.diagnostics
            + bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        )[-6000:]

    def start(self, enabled: bool = False, *, automatic: bool = False) -> None:
        self.ready = False
        self.waiting = False
        self.enabled = enabled
        self.auto_attempt = enabled and automatic
        self.auto_timer.stop()
        self.restarting = True
        self.timer.stop()
        self.ws.abort()
        self._pending_start = (enabled, automatic)
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            return  # finished starts the latest request without blocking the GUI.
        self._launch_pending()

    def _launch_pending(self):
        if self.closing or self._pending_start is None:
            return
        enabled, _automatic = self._pending_start
        self._pending_start = None
        self.restarting = False
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.token = secrets.token_urlsafe(32)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("LINJIE_WORKER_TOKEN", self.token)
        self.process.setProcessEnvironment(environment)
        args = ["--worker", "--data-dir", str(self.settings.directory), "--port", str(self.port)]
        if enabled:
            args.append("--qq")
        if not getattr(sys, "frozen", False):
            args = [str(Path(__file__).resolve().parents[3] / "desktop.py"), *args]
        self.process.start(sys.executable, args)
        self.status.emit("connecting" if enabled else "stopped")
        self.polls = 0
        self.timer.start()
        if self.auto_attempt and not self.auto_timer.isActive():
            self.auto_timer.start(20_000)

    def _stop_auto_attempt(self):
        if self.auto_attempt and not self.closing:
            self.start(False)

    def _process_error(self, error):
        if error == QProcess.FailedToStart and not self.closing and not self.restarting:
            self.ready = False
            self.timer.stop()
            if self.auto_attempt:
                self.auto_timer.start(0)
                return
            self.status.emit("error")

    def _finished(self, code, status):
        self.ready = False
        if self.restarting and self._pending_start is not None and not self.closing:
            QTimer.singleShot(0, self._launch_pending)
            return
        if not self.closing and not self.restarting:
            self.timer.stop()
            if self.auto_attempt:
                self.auto_timer.start(0)
                return
            self.status.emit("error")
            self.error.emit("互动服务已退出，播放不受影响")

    def _health(self):
        if self.waiting:
            return
        self.polls += 1
        if self.polls > 35:
            self.timer.stop()
            if self.auto_attempt:
                self.auto_timer.start(0)
                return
            self.error.emit("互动服务未就绪，请重新连接")
            return
        self.waiting = True
        token = self.token
        reply = self.network.get(QNetworkRequest(QUrl(f"http://127.0.0.1:{self.port}/healthz")))

        def done():
            if token != self.token or self.restarting or self.closing:
                reply.deleteLater()
                return
            self.waiting = False
            if reply.error() == QNetworkReply.NoError:
                self.ready = True
                self.timer.stop()
                self.ws.open(QUrl(f"ws://127.0.0.1:{self.port}/api/stage/v1/events"))
                self.refresh()
            reply.deleteLater()

        reply.finished.connect(done)

    def _authenticate(self):
        self.ws.sendTextMessage(json.dumps({"token": self.token}))

    def _reconnect(self):
        if not self.closing and not self.restarting and self.process.state() != QProcess.NotRunning:
            self.polls = 0
            self.timer.start()

    def _message(self, raw):
        message = json.loads(raw)
        self.event.emit(message)
        if message["type"] == "bot.state":
            self._publish_status(message["payload"]["state"])
        elif message["type"] == "stage.snapshot":
            self._publish_status(message["payload"].get("bot_state", "stopped"))
        if message["type"] == "raffle.updated":
            self.refresh()

    def _publish_status(self, state):
        if self.auto_attempt and state == "connected":
            self.auto_attempt = False
            self.auto_timer.stop()
        self.status.emit(state)

    def request(
        self,
        method: str,
        route: str,
        data: dict | None = None,
        callback=None,
        finished=None,
        *,
        report_error=None,
    ):
        token = self.token
        request = QNetworkRequest(QUrl(f"http://127.0.0.1:{self.port}/api/stage/v1/{route}"))
        request.setRawHeader(b"Authorization", f"Bearer {token}".encode())
        request.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        request.setTransferTimeout(10000)
        body = QByteArray(json.dumps(data or {}, ensure_ascii=False).encode())
        reply = self.network.sendCustomRequest(request, method.encode(), body)

        def done():
            ok = False
            try:
                if token != self.token or self.restarting or self.closing:
                    return
                raw = bytes(reply.readAll())
                payload = json.loads(raw) if raw else {}
                if reply.error() != QNetworkReply.NoError:
                    if self.auto_attempt and not raw:
                        return
                    if report_error is None or report_error():
                        detail = payload.get("detail", "互动服务暂不可用")
                        self.error.emit(detail if isinstance(detail, str) else "请检查抽奖设置")
                else:
                    ok = True
                    if callback:
                        callback(payload)
            except (ValueError, TypeError):
                if report_error is None or report_error():
                    self.error.emit("互动服务返回了无效数据")
            finally:
                if finished:
                    finished(ok)
                reply.deleteLater()

        reply.finished.connect(done)

    def refresh(self):
        self._raffle_refresh += 1
        revision = self._raffle_refresh

        def updated(records):
            if revision == self._raffle_refresh:
                self.rafflesChanged.emit(records)

        self.request("GET", "raffles", callback=updated)

    def close(self):
        self.closing = True
        self._pending_start = None
        self.timer.stop()
        self.auto_timer.stop()
        self.ws.abort()
        self.process.kill()
        wait_for_process(self.process, 3000)
