"""双解码槽、主副屏帧分发和统一音频输出。"""

import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import (
    QAudioOutput,
    QMediaDevices,
    QMediaMetaData,
    QMediaPlayer,
    QVideoFrame,
    QVideoSink,
)

from linjie_stage.stage.document import media_kind
from linjie_stage.stage.models import Cue


def presentation_frame(picture, source):
    """Give each renderer its own frame while retaining presentation metadata.

    toImage() applies surface transforms, but not the frame's rotation/mirror.
    """
    result = QVideoFrame(picture)
    result.setRotation(source.rotation())
    result.setMirrored(source.mirrored())
    result.setStartTime(source.startTime())
    result.setEndTime(source.endTime())
    result.setSubtitleText(source.subtitleText())
    return result


class Playback(QObject):
    changed = Signal()
    ended = Signal(str)
    error = Signal(str)
    ready = Signal()
    slotReset = Signal(int)

    def __init__(self, *, honor_end_modes=False):
        super().__init__()
        self.players = [QMediaPlayer(self), QMediaPlayer(self)]
        self.audio = [QAudioOutput(self), QAudioOutput(self)]
        self.sources = [QVideoSink(self), QVideoSink(self)]
        self.targets = [[], []]
        self.frames = [QVideoFrame(), QVideoFrame()]
        # Each QQuickWindow gets a decoder bound to its own sink/RHI. Hardware
        # frames never cross render devices. The monitor has no audio output.
        self.direct = os.environ.get("LINJIE_VIDEO_OUTPUT", "direct") != "cpu"
        self.monitors = [QMediaPlayer(self), QMediaPlayer(self)]
        self.monitor_sinks = [None, None]
        self._monitor_sources = [QVideoSink(self), QVideoSink(self)]
        self._received = [0, 0]
        self._consumed = [0, 0]
        self._last_frame_at = [0.0, 0.0]
        self._last_progress_at = time.monotonic()
        self._stalled = False
        self._conversion_ms = 0.0
        self._conversion_max_ms = 0.0
        self._monitor_sync_at = 0.0
        self._watched_sinks = [None, None]
        self._monitor_waiting = [False, False]
        self._monitor_received = [False, False]
        self._sample_signatures = [None, None]
        self._frame_formats = [{}, {}]
        self.fault = ""
        self._revisions = [0, 0]
        self._connections = [[], []]
        self.layers = [
            {"source": "", "kind": "image", "opacity": 0.0, "volume": 1.0} for _ in range(2)
        ]
        self.active = -1
        self.cue = None
        self.output = "show"
        self.previous_output = "show"
        self.master_volume = 1.0
        self.muted = False
        self.playing = False
        self.honor_end_modes = honor_end_modes
        self.position = 0
        self.duration = 0
        self._image_started = 0.0
        self._pending_position = 0
        self._waiting = False
        self._ended = False
        self.previous_slot = -1
        self._show_resume = None
        self._content_mode = "show"
        self.standby_path = ""
        self.standby_volume = 1.0
        self.image_resolver = lambda path: path
        self.media_resolver = lambda path: (path, 1.0)
        self._source_gains = [1.0, 1.0]
        self.load_timer = QTimer(self)
        self.load_timer.setSingleShot(True)
        self.load_timer.setInterval(15000)
        self.load_timer.timeout.connect(lambda: self._error(self.active, "素材加载超时"))
        for i, player in enumerate(self.players):
            player.setAudioOutput(self.audio[i])
            player.setVideoSink(self.sources[i])
            self._connect_slot(i)
            self.monitors[i].setVideoSink(self._monitor_sources[i])
            self.monitors[i].tracksChanged.connect(
                lambda i=i: self.monitors[i].setActiveAudioTrack(-1),
                Qt.ConnectionType.QueuedConnection)
            self.monitors[i].errorOccurred.connect(
                lambda _code, text, i=i: self.error.emit("中控监看异常：" + text)
                if self.monitor_sinks[i] is not None else None
            )
        self.frame_timer = QTimer(self)
        # No video is loaded yet. Avoid waking both decks 60 times per second at idle.
        self.frame_timer.setInterval(250)
        self.frame_timer.timeout.connect(self._drain_frames)
        self.frame_timer.start()
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _invalidate_slot(self, index):
        self._revisions[index] += 1
        for signal, callback in self._connections[index]:
            signal.disconnect(callback)
        self._connections[index].clear()

    def _connect_slot(self, index):
        revision = self._revisions[index]
        player = self.players[index]
        handlers = (
            (player.positionChanged, self._position),
            (player.durationChanged, self._duration),
            (player.mediaStatusChanged, self._media_status),
            (player.errorOccurred, lambda i, error, text: self._error(i, text)),
        )
        self._watch_sink(index, player.videoSink())
        for signal, handler in handlers:
            def deliver(*args, handler=handler):
                # disconnect() does not remove events already queued by Qt.
                if revision == self._revisions[index]:
                    handler(index, *args)
            signal.connect(deliver, Qt.ConnectionType.QueuedConnection)
            self._connections[index].append((signal, deliver))

    def _clear_slot(self, index):
        self._invalidate_slot(index)
        # Both renderers reuse this slot. Stop the old sessions before clearing
        # their sinks, including same-file replays and detached monitor sinks.
        for player in (self.players[index], self.monitors[index]):
            player.stop()
            player.setSource(QUrl())
            sink = player.videoSink()
            if sink is not None:
                sink.setVideoFrame(QVideoFrame())
        self.frames[index] = QVideoFrame()
        self._received[index] = self._consumed[index] = 0
        self._monitor_waiting[index] = self._monitor_received[index] = False
        self._last_frame_at[index] = time.monotonic()
        self._connect_slot(index)
        # VideoOutput.KeepLastFrame retains a separate displayed frame even
        # after its QVideoSink is invalidated. Clear that renderer cache too.
        self.slotReset.emit(index)

    def _watch_sink(self, index, sink):
        # Python callbacks on decoder threads can deadlock stop() against the
        # GIL; queued callbacks can accumulate. Pull the backend's latest frame.
        self._watched_sinks[index] = sink
        self._sample_signatures[index] = None

    def _drain_frames(self):
        for index in range(2):
            monitor_sink = self.monitor_sinks[index]
            if (monitor_sink is not None
                    and (self._monitor_waiting[index] or not self._monitor_received[index])):
                frame = monitor_sink.videoFrame()
                arrived = (frame.isValid()
                           and not self.players[index].source().isEmpty()
                           and self.monitors[index].source() == self.players[index].source()
                           and abs(frame.startTime() / 1000
                                   - self.players[index].position()) < 200)
                del frame
                if arrived:
                    self._monitor_received[index] = True
                    self._monitor_waiting[index] = False
                    if self.players[index].playbackState() != QMediaPlayer.PlayingState:
                        self.monitors[index].pause()
            sink = self._watched_sinks[index]
            if sink is None:
                continue
            frame = sink.videoFrame()
            signature = (frame.startTime(), frame.endTime()) if frame.isValid() else None
            if signature is None or signature == self._sample_signatures[index]:
                continue
            self._sample_signatures[index] = signature
            self._received[index] += 1
            self._last_frame_at[index] = time.monotonic()
            self._frame_formats[index] = {"handle": str(frame.handleType()),
                                          "pixel_format": str(frame.pixelFormat()),
                                          "size": [frame.width(), frame.height()]}
            if not self.direct:
                self._frame(index, frame)
            del frame
            received = self._received[index]
            if self.direct and received != self._consumed[index]:
                self._consumed[index] = received
        if self.direct and self.active >= 0 and self._waiting and self._received[self.active]:
            self._ready()

    @Slot(int, QObject, bool)
    def attachSurface(self, index, sink, monitor):
        if not monitor or not self.direct:
            self.attachSink(index, sink)
            return
        if self.monitor_sinks[index] is sink:
            return
        if self.monitor_sinks[index] is not None:
            self.detachSurface(index, self.monitor_sinks[index], True)
        self.monitor_sinks[index] = sink
        self._monitor_received[index] = False
        player = self.monitors[index]
        player.setVideoSink(sink)
        self._sync_monitor(index, force=True)

    @Slot(int, QObject, bool)
    def detachSurface(self, index, sink, monitor):
        if not monitor or not self.direct:
            self.detachSink(index, sink)
        elif self.monitor_sinks[index] is sink:
            self.monitors[index].pause()
            self.monitors[index].setVideoSink(self._monitor_sources[index])
            self.monitor_sinks[index] = None

    def _sync_monitor(self, index, force=False):
        if not self.direct or self.monitor_sinks[index] is None:
            return
        primary, monitor = self.players[index], self.monitors[index]
        source = primary.source()
        if source != monitor.source():
            monitor.stop()
            self._monitor_received[index] = False
            monitor.videoSink().setVideoFrame(QVideoFrame())
            monitor.setSource(source)
            force = True
        monitor.setLoops(primary.loops())
        if source.isEmpty():
            return
        if force or abs(monitor.position() - primary.position()) > 150:
            monitor.setPosition(primary.position())
        if primary.playbackState() == QMediaPlayer.PlayingState:
            monitor.play()
        else:
            # Decode the requested paused frame once, then pause on arrival.
            if force:
                self._monitor_waiting[index] = True
                monitor.play()
            elif not self._monitor_waiting[index]:
                monitor.pause()

    @Slot(int, QObject)
    def attachSink(self, index, sink):
        if sink not in self.targets[index]:
            self.targets[index].append(sink)
            if self.direct:
                self.players[index].setVideoSink(sink)
                self._watch_sink(index, sink)
                if self.frames[index].isValid():
                    sink.setVideoFrame(self.frames[index])
                return
            frame = self.frames[index]
            if frame.isValid():
                sink.setSubtitleText(frame.subtitleText())
                sink.setVideoFrame(presentation_frame(frame.toImage(), frame))

    @Slot(int, QObject)
    def detachSink(self, index, sink):
        if sink in self.targets[index]:
            self.targets[index].remove(sink)
            if self.direct and self.players[index].videoSink() is sink:
                target = self.targets[index][-1] if self.targets[index] else self.sources[index]
                self.players[index].setVideoSink(target)
                self._watch_sink(index, target)

    def _frame(self, index, frame):
        if frame.isValid():
            started = time.perf_counter()
            # Decoder/GPU buffers must not outlive their device or be shared
            # across two QQuickWindow render threads. Publish owned CPU pixels.
            # Retain the last good frame through invalid/end/scene-graph events.
            picture = frame.toImage()
            if picture.isNull():
                return
            picture = picture.copy()
            frame = presentation_frame(picture, frame)
            self.frames[index] = frame
            for target in self.targets[index]:
                target.setSubtitleText(frame.subtitleText())
                target.setVideoFrame(presentation_frame(picture, frame))
            self._conversion_ms = (time.perf_counter() - started) * 1000
            self._conversion_max_ms = max(self._conversion_max_ms, self._conversion_ms)
            if index == self.active and self._waiting:
                self._ready()

    def _position(self, index, value):
        if index == self.active and self.cue and media_kind(self.cue.path) != "image":
            if self.position != value:
                self._last_progress_at = time.monotonic()
            self.position = value
            self.changed.emit()

    def _duration(self, index, value):
        if index == self.active:
            self.duration = value
            self.changed.emit()

    def _media_status(self, index, status):
        if index != self.active:
            return
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            if self._pending_position:
                self.players[index].setPosition(self._pending_position)
                self._pending_position = 0
            if (
                self._waiting
                and self.cue
                and media_kind(self.cue.path) == "audio"
            ):
                self.layers[index]["kind"] = "audio"
                self._ready()
        if status == QMediaPlayer.EndOfMedia and not self._ended:
            self._finish()

    def _error(self, index, text):
        if index == self.active:
            self.load_timer.stop()
            self.playing = False
            self.fault = text or "素材无法播放"
            for player in self.players + self.monitors:
                player.pause()
            self.error.emit(text or "素材无法播放")
            self.changed.emit()

    def play(self, cue: Cue, position: int = 0, resume: bool = True, output: str = "show"):
        if not Path(cue.path).is_file():
            self.error.emit("素材不存在，请重新选择文件")
            return False
        kind = media_kind(cue.path)
        display = self.image_resolver(cue.path) if kind == "image" else cue.path
        if not display:
            self.error.emit("图片正在解析或无法读取，请查看素材状态")
            return False
        source_path, source_gain = ((cue.path, 1.0) if kind == "image"
                                    else self.media_resolver(cue.path))
        if kind != "image" and cue.volume > source_gain + 0.000001:
            self.error.emit("放大播放尚未准备好，请重新匹配音量")
            return False
        self.load_timer.stop()
        old = self.active
        self.active = 0 if old != 0 else 1
        self.previous_slot = old
        self.cue = cue.model_copy(deep=True)
        self.output = output
        self._content_mode = output
        self.position = position
        self.duration = 0
        self.playing = resume
        self._ended = False
        self._stalled = False
        self.fault = ""
        self._last_progress_at = time.monotonic()
        self._pending_position = position
        self._image_started = time.monotonic() - position / 1000
        self.layers[self.active] = {
            "source": QUrl.fromLocalFile(display).toString(),
            "kind": kind,
            "opacity": 0.0,
            "volume": cue.volume,
        }
        self._source_gains[self.active] = source_gain
        if kind == "video":
            self.frame_timer.setInterval(16)
        self._waiting = kind != "image"
        self._clear_slot(self.active)
        self.audio[self.active].setVolume(0)
        if self._waiting:
            self.load_timer.start()
            self.players[self.active].setSource(QUrl.fromLocalFile(source_path))
            # 同一槽重播相同文件时 Qt 不会再次发 durationChanged / LoadedMedia。
            self.duration = self.players[self.active].duration()
            if self.duration:
                self.players[self.active].setPosition(position)
                self._pending_position = 0
            looping = output == "standby" or (self.honor_end_modes and cue.mode == "loop")
            self.players[self.active].setLoops(QMediaPlayer.Infinite if looping else 1)
            # 先解码一帧，暂停的恢复也能得到预览。
            self.players[self.active].play()
            self._sync_monitor(self.active, force=True)
        else:
            self._ready()
        self.changed.emit()
        return True

    def _ready(self):
        if (self.direct and self._waiting and self.active >= 0
                and self.layers[self.active]["kind"] == "video"
                and (not self._received[self.active]
                     or (self.monitor_sinks[self.active] is not None
                         and not self._monitor_received[self.active]))):
            # The monitor decodes independently. Keep the previous content/PPT
            # until every attached renderer has a frame from the new session.
            return
        self.load_timer.stop()
        self._waiting = False
        if not self.playing and self.active >= 0:
            self.players[self.active].pause()
        if self.active >= 0:
            self.layers[self.active]["opacity"] = 1.0
        if self.previous_slot >= 0 and self.previous_slot != self.active:
            self.players[self.previous_slot].pause()
            self.monitors[self.previous_slot].pause()
            self.layers[self.previous_slot]["opacity"] = 0.0
        self.previous_slot = -1
        # The previous decoder is paused now; image/audio playback needs no video polling.
        self.frame_timer.setInterval(
            16 if self.active >= 0 and self.layers[self.active]["kind"] == "video" else 250)
        self._volumes()
        if self.active >= 0:
            self._sync_monitor(self.active)
        self.changed.emit()
        self.ready.emit()

    def _volumes(self):
        for i, audio in enumerate(self.audio):
            gain = self.layers[i]["opacity"] * self.master_volume
            gain *= self.layers[i]["volume"]
            gain /= self._source_gains[i]
            audio.setMuted(self.muted)
            audio.setVolume(gain if self.output not in ("black", "blank") else 0)

    def pause(self):
        if not self.cue:
            return
        self.playing = not self.playing
        self._last_progress_at = time.monotonic()
        self._stalled = False
        self.fault = ""
        if self.playing:
            self._ended = False
        if media_kind(self.cue.path) != "image":
            self.players[self.active].play() if self.playing else self.players[self.active].pause()
        elif self.playing:
            self._image_started = time.monotonic() - self.position / 1000
        self._sync_monitor(self.active, force=True)
        self.changed.emit()

    def seek(self, value: int):
        self.position = max(0, min(int(value), self.duration or int(value)))
        self._ended = False
        self._stalled = False
        self._last_progress_at = time.monotonic()
        self.fault = ""
        if self.active >= 0 and self.cue:
            if media_kind(self.cue.path) != "image":
                self.players[self.active].setPosition(self.position)
                self._last_frame_at[self.active] = time.monotonic()
                self._sync_monitor(self.active, force=True)
            else:
                self._image_started = time.monotonic() - self.position / 1000
        self.changed.emit()

    def _tick(self):
        now = time.monotonic()
        if now - self._monitor_sync_at > .5:
            self._monitor_sync_at = now
            for index in range(2):
                self._sync_monitor(index)
            self._check_health(now)
        if self.playing and self.cue and media_kind(self.cue.path) == "image":
            self.position = int((time.monotonic() - self._image_started) * 1000)
            self.changed.emit()

    def _check_health(self, now):
        if (not self.playing or self._waiting or self._ended or self._stalled
                or not self.cue or self.active < 0):
            return
        kind = media_kind(self.cue.path)
        if kind == "image":
            return
        frames_stale = kind == "video" and now - self._last_frame_at[self.active] > 5
        position_stale = now - self._last_progress_at > 5
        if frames_stale or position_stale:
            self._stalled = True
            self.fault = "视频画面停止更新" if frames_stale else "播放进度停止更新"
            self.error.emit("播放异常：" + self.fault + "。可重播当前节目，或切换待机。")
            self.changed.emit()

    def diagnostics(self):
        metadata = self.players[self.active].metaData() if self.active >= 0 else None
        return {"mode": "direct" if self.direct else "cpu",
                    "sampled_frames": self._received[:],
                    "pending_application_frames": 0,
                    "last_frame_age_s": [time.monotonic() - t if t else None
                                         for t in self._last_frame_at],
                    "conversion_ms": self._conversion_ms,
                    "conversion_max_ms": self._conversion_max_ms,
                    "active": self.active, "position": self.position,
                    "playing": self.playing, "waiting": self._waiting,
                    "stalled": self._stalled,
                    "source": self.cue.path if self.cue else "",
                    "frame_formats": self._frame_formats,
                    "metadata": {key: metadata.stringValue(getattr(QMediaMetaData, key))
                                 for key in ("Resolution", "VideoFrameRate", "VideoCodec")}
                                if metadata else {},
                    "monitor_attached": [s is not None for s in self.monitor_sinks],
                    "monitor_ready": self._monitor_received[:],
                    "monitor_state": [str(m.playbackState()) for m in self.monitors],
                    "monitor_drift_ms": [m.position() - p.position()
                                         for m, p in zip(self.monitors, self.players, strict=True)]}

    def _finish(self):
        self._ended = True
        self.playing = False
        self.changed.emit()
        if self.cue and self._content_mode == "show":
            self.ended.emit(self.cue.id)

    def suspend(self):
        for player in self.players + self.monitors:
            player.pause()
        self.playing = False
        self.changed.emit()

    def idle(self):
        self._show_resume = None
        self.set_output("standby")
        self._show_resume = None

    def set_output(self, mode: str):
        if mode == "standby":
            if not Path(self.standby_path).is_file():
                if self.cue and self._content_mode == "show":
                    self._show_resume = (
                        self.cue.model_copy(deep=True),
                        self.position,
                        self.playing,
                    )
                self.load_timer.stop()
                self._waiting = False
                for player in self.players + self.monitors:
                    player.pause()
                self.playing = False
                self.output = self._content_mode = "blank"
                self._volumes()
                self.changed.emit()
                return
            if self._content_mode == "standby" and self.cue and self.cue.path == self.standby_path:
                self.output = "standby"
                self._volumes()
                self.changed.emit()
                return
            if self.cue and self._content_mode == "show":
                self._show_resume = (self.cue.model_copy(deep=True), self.position, self.playing)
            self.play(
                Cue(path=self.standby_path, mode="loop", volume=self.standby_volume, fade=0),
                output="standby",
            )
        elif mode == "show" and self._content_mode in ("standby", "blank"):
            if self._show_resume:
                cue, position, playing = self._show_resume
                self._show_resume = None
                self.play(cue, position, playing)
            else:
                self.output = self._content_mode = "show"
                self.reset()
        elif mode in ("black", "show", "blank"):
            self.output = mode
            self._volumes()
            self.changed.emit()

    def black(self):
        if self.output == "black":
            self.set_output(self.previous_output)
        else:
            self.previous_output = self.output
            self.set_output("black")

    def set_volume(self, volume):
        self.master_volume = min(1.0, max(0.0, float(volume)))
        if self.master_volume > 0:
            self.muted = False
        self._volumes()
        self.changed.emit()

    def toggle_mute(self):
        if self.master_volume == 0:
            self.master_volume = 1.0
            self.muted = False
        else:
            self.muted = not self.muted
        self._volumes()
        self.changed.emit()

    def standby(self):
        self.set_output("show" if self.output in ("standby", "blank") else "standby")

    def update_cue(self, cue: Cue):
        if (
            self.cue
            and self.cue.id == cue.id
            and self.cue.path == cue.path
            and self._content_mode == "show"
        ):
            if media_kind(cue.path) != "image":
                path, gain = self.media_resolver(cue.path)
                if (self.players[self.active].source() != QUrl.fromLocalFile(path)
                        or gain != self._source_gains[self.active]):
                    self.play(cue, self.position, self.playing, self._content_mode)
                    return
            self.cue = cue.model_copy(deep=True)
            self.layers[self.active]["volume"] = cue.volume
            if self.honor_end_modes and media_kind(cue.path) != "image":
                looping = QMediaPlayer.Infinite if cue.mode == "loop" else 1
                self.players[self.active].setLoops(looping)
            self._volumes()
            self.changed.emit()

    def set_device(self, index):
        devices = QMediaDevices.audioOutputs()
        if 0 <= index < len(devices):
            for audio in self.audio:
                audio.setDevice(devices[index])

    def set_device_id(self, device_id: str):
        device = next(
            (d for d in QMediaDevices.audioOutputs() if bytes(d.id()).hex() == device_id),
            QMediaDevices.defaultAudioOutput(),
        )
        for audio in self.audio:
            audio.setDevice(device)

    def reset(self):
        """清空素材预览，避免不可读取的新选择仍显示旧素材。"""
        self.load_timer.stop()
        self.frame_timer.setInterval(250)
        for i in range(2):
            self._clear_slot(i)
        self.cue = None
        self.fault = ""
        self._stalled = False
        self.active = self.previous_slot = -1
        self._waiting = self.playing = False
        self.position = self.duration = 0
        self.layers = [
            {"source": "", "kind": "image", "opacity": 0.0, "volume": 1.0} for _ in range(2)
        ]
        self.changed.emit()

    def close(self):
        self.load_timer.stop()
        self.timer.stop()
        self.frame_timer.stop()
        for monitor in self.monitors:
            monitor.stop()
            monitor.setSource(QUrl())
            monitor.setVideoSink(None)
        for i, player in enumerate(self.players):
            self._invalidate_slot(i)
            player.stop()
            player.setSource(QUrl())
            player.setVideoSink(None)
            self._watched_sinks[i] = None
        self.frames = [QVideoFrame(), QVideoFrame()]
