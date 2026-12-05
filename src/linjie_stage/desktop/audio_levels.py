"""Background loudness measurement and lossless, peak-safe amplification caches.

The original media is never rewritten. Video packets are copied unchanged;
only audio is decoded into a lossless playback copy when amplification is needed.
Qt's output volume then provides immediate adjustment within that copy's headroom.
"""

import json
import math
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from linjie_stage.stage.document import write_json
from linjie_stage.stage.media import fingerprint, media_kind

TARGET_LUFS = -18.0
PEAK_CEILING = -1.5
MAX_VOLUME = 16.0
MAX_AUTO_GAIN_DB = 18.0


class Cancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel.is_set():
        raise Cancelled


def audio_stream(container):
    streams = list(container.streams.audio)
    return next((s for s in streams if s.disposition & s.disposition.default),
                streams[0] if streams else None)


def drain(graph):
    import av

    while True:
        try:
            yield graph.pull()
        except (av.error.BlockingIOError, av.error.EOFError):
            return


def measure_audio(path, cancel, progress=lambda _: None):
    import av

    check_cancel(cancel)
    with (av.open(path) as container,
          tempfile.TemporaryDirectory(prefix="linjie-meter-") as temporary):
        stream = audio_stream(container)
        if stream is None:
            return {"status": "no_audio", "eligible": False, "hint": "没有音轨，已跳过"}
        duration = float(stream.duration * stream.time_base) if stream.duration else 0
        # Read filter metadata, never the process-global FFmpeg log callback:
        # Qt also owns that callback while its playback backend is running.
        report = Path(temporary) / "levels.txt"
        peak_report = Path(temporary) / "peaks.txt"
        graph = av.filter.Graph()
        graph.threads = 1
        source = graph.add_abuffer(template=stream)
        floating = graph.add("aformat", "sample_fmts=dbl")
        oversample = graph.add("aresample", "192000")
        peaks = graph.add("astats", "metadata=1:measure_perchannel=none:measure_overall=Peak_level")
        peak_writer = graph.add("ametadata", mode="print", file=str(peak_report), direct="1",
                                key="lavfi.astats.Overall.Peak_level")
        meter = graph.add("ebur128", "metadata=1:dualmono=true")
        printer = graph.add("ametadata", mode="print", file=str(report), direct="1",
                            key="lavfi.r128.I")
        sink = graph.add("abuffersink")
        graph.link_nodes(source, floating, oversample, peaks, peak_writer, meter, printer, sink)
        graph.configure()
        try:
            frames = 0
            for frame in container.decode(stream):
                check_cancel(cancel)
                graph.push(frame)
                for _ in drain(graph):
                    pass
                frames += 1
                if frames % 64 == 0 and duration and frame.time is not None:
                    progress(min(0.99, max(0, frame.time / duration)))
            graph.push(None)
            for _ in drain(graph):
                pass
        finally:
            del graph, source, floating, oversample, peaks, peak_writer, meter, printer, sink
        measured = {}
        for file in (report, peak_report):
            with file.open(encoding="utf-8") as lines:
                for line in lines:
                    if line.startswith("lavfi.") and "=" in line:
                        key, value = line.strip().split("=", 1)
                        measured[key] = float(value)
        loudness = measured.get("lavfi.r128.I", -70)
        # Measure floating-point audio at 192 kHz to include intersample peaks
        # and the final partial loudness block, without rounded peak metadata.
        peak = measured.get("lavfi.astats.Overall.Peak_level", -math.inf)
    if not math.isfinite(peak):
        return {"status": "silent", "eligible": False, "hint": "全程无声音，已跳过"}
    if loudness <= -69.9:
        hint = "声音极轻，无法可靠匹配" if peak < -50 else "声音过短，建议手动调整"
        return {"status": "short", "eligible": False, "hint": hint, "peak": peak,
                "headroom": min(MAX_VOLUME, max(1.0, 10 ** ((PEAK_CEILING - peak) / 20)))}
    quiet = loudness < -55 or peak < -50
    gain_db = min(TARGET_LUFS - loudness, PEAK_CEILING - peak, MAX_AUTO_GAIN_DB)
    volume = min(MAX_VOLUME, max(0.001, 10 ** (gain_db / 20)))
    headroom = min(MAX_VOLUME, max(1.0, 10 ** ((PEAK_CEILING - peak) / 20)))
    limited = gain_db < TARGET_LUFS - loudness - 0.15
    return {
        "status": "quiet" if quiet else "ready", "eligible": True,
        "hint": "声音很轻，可能只有底噪，默认不选" if quiet else "可匹配",
        "loudness": loudness, "peak": peak, "volume": volume,
        "headroom": headroom, "limited": limited,
    }


def amplify_media(path, destination, gain, cancel, progress=lambda _: None):
    import av

    temporary = destination.with_suffix(".partial.mkv")
    try:
        with av.open(path) as original, av.open(str(temporary), "w", format="matroska") as output:
            incoming = audio_stream(original)
            if incoming is None:
                raise ValueError("素材没有音轨")
            output.metadata.update(original.metadata)
            audio = output.add_stream("flac", rate=incoming.codec_context.sample_rate)
            audio.layout = incoming.codec_context.layout
            audio.codec_context.format = "s32"
            audio.metadata.update(incoming.metadata)
            audio.disposition = incoming.disposition
            copies = {}
            if media_kind(path) == "video":
                for stream in original.streams:
                    if stream.type == "video":
                        copies[stream.index] = output.add_stream_from_template(stream)
            graph = av.filter.Graph()
            graph.threads = 1
            source = graph.add_abuffer(template=incoming)
            gain_filter = graph.add("volume", f"volume={gain:.12f}:precision=double")
            fmt = graph.add("aformat", "sample_fmts=s32")
            sink = graph.add("abuffersink")
            source.link_to(gain_filter)
            gain_filter.link_to(fmt)
            fmt.link_to(sink)
            graph.configure()
            duration = float(incoming.duration * incoming.time_base) if incoming.duration else 0
            packets = 0

            def encode_frames():
                for converted in drain(graph):
                    for packet in audio.encode(converted):
                        output.mux(packet)

            for packet in original.demux([incoming, *[s for s in original.streams
                                                       if s.index in copies]]):
                check_cancel(cancel)
                if packet.stream.index in copies:
                    if packet.dts is not None:
                        packet.stream = copies[packet.stream.index]
                        output.mux(packet)
                else:
                    for frame in packet.decode():
                        graph.push(frame)
                        encode_frames()
                        packets += 1
                        if packets % 64 == 0 and duration and frame.time is not None:
                            progress(min(0.99, max(0, frame.time / duration)))
            graph.push(None)
            encode_frames()
            for packet in audio.encode():
                output.mux(packet)
        check_cancel(cancel)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


class AudioCache:
    def __init__(self, directory):
        self.directory = directory / "audio-levels"

    def _file(self, key):
        return self.directory / f"v1-{key}.json"

    def read(self, path):
        try:
            key = fingerprint(path)
            result = json.loads(self._file(key).read_text(encoding="utf-8"))
            if result.get("key") == key:
                return result
        except (OSError, ValueError, TypeError):
            pass
        return None

    def inspect(self, path, cancel, progress=lambda _: None):
        cached = self.read(path)
        if cached:
            return cached
        key = fingerprint(path)
        result = measure_audio(path, cancel, progress)
        check_cancel(cancel)
        if fingerprint(path) != key:
            raise ValueError("文件已改变，请重新检查")
        result["key"] = key
        self.directory.mkdir(parents=True, exist_ok=True)
        write_json(self._file(key), result)
        return result

    def prepare(self, path, requested, cancel, progress=lambda _: None, *, manual=False):
        info = self.inspect(path, cancel, progress)
        if not info.get("eligible") and not (manual and "headroom" in info):
            raise ValueError(info["hint"])
        volume = min(requested, info["headroom"])
        if volume > 1:
            destination = self.directory / f"v1-{info['key']}.mkv"
            if not destination.is_file():
                amplify_media(path, destination, info["headroom"], cancel, progress)
            if fingerprint(path) != info["key"]:
                raise ValueError("文件已改变，请重新检查")
            info = info | {"prepared": True}
            write_json(self._file(info["key"]), info)
        return info, volume

    def resolve(self, path):
        info = self.read(path)
        if info and info.get("prepared"):
            destination = self.directory / f"v1-{info['key']}.mkv"
            if destination.is_file():
                return str(destination), info["headroom"]
        return path, 1.0


class AudioMatch(QObject):
    changed = Signal()
    manualChanged = Signal()
    matched = Signal(dict)
    failed = Signal(str)

    def __init__(self, directory, parent=None):
        super().__init__(parent)
        self.cache = AudioCache(directory)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audio-match")
        self.cancel_event = threading.Event()
        self.jobs = {}
        self.rows = []
        self.phase = "idle"
        self.progress = 0.0
        self.message = ""
        self.result_count = 0
        self.closed = False
        self.generation = 0
        self._events = []
        self._event_lock = threading.Lock()
        self._preparing = {}
        self._manual_events = {}
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self._poll)

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {"phase": self.phase, "busy": self.phase in ("scan", "prepare"),
                "rows": self.rows, "progress": self.progress, "message": self.message,
                "selected": sum(row["selected"] for row in self.rows),
                "resultCount": self.result_count}

    def _post(self, event):
        with self._event_lock:
            self._events.append(event)

    def _submit(self, task, callback):
        future = self.executor.submit(task)
        self.jobs[future] = callback
        self.timer.start()

    def _drain_events(self):
        with self._event_lock:
            events, self._events = self._events, []
        for generation, callback, args in events:
            if generation == self.generation and not self.closed:
                callback(*args)

    def _poll(self):
        self._drain_events()
        for future, callback in list(self.jobs.items()):
            if not future.done():
                continue
            del self.jobs[future]
            try:
                result = future.result()
            except Cancelled:
                continue
            except Exception as error:
                result = {"error": str(error)}
            if not self.closed:
                # A worker can finish after the first event snapshot. Publish
                # its last row/progress events before enabling the next step.
                self._drain_events()
                callback(result)
        if not self.jobs:
            self.timer.stop()

    def _progress(self, index, count, portion, message):
        self.progress = (index + portion) / max(1, count)
        self.message = message
        self.changed.emit()

    def open(self, items):
        self.cancel()
        self.rows = [dict(item, selected=item["volume"] > 0, eligible=False,
                          touched=False, status="pending", hint="正在检查声音…") for item in items]
        self.phase = "scan" if items else "choose"
        self.progress = 0
        self.message = "正在检查素材声音…" if items else "素材库中还没有音视频"
        self.changed.emit()
        cancel, generation = self.cancel_event, self.generation

        def scan():
            for index, item in enumerate(items):
                check_cancel(cancel)
                path = item["path"]
                try:
                    info = self.cache.inspect(path, cancel,
                        lambda part, i=index, title=item["title"]:
                        self._post((generation, self._progress,
                                    (i, len(items), part, f"正在检查：{title}"))))
                except Cancelled:
                    raise
                except Exception as error:
                    from loguru import logger

                    logger.warning("音量检查失败：{} ({})", path, error)
                    info = {"status": "error", "eligible": False,
                            "hint": "无法读取，检查文件后重试"}
                self._post((generation, self._scanned, (index, info)))
            return {}

        def finished(result):
            if generation != self.generation:
                return
            self.phase = "choose"
            self.progress = 1
            self.message = result.get("error", "")
            self.changed.emit()

        if items:
            self._submit(scan, finished)

    def _scanned(self, index, info):
        row = self.rows[index]
        info = dict(info)
        row["volume_target"] = info.pop("volume", 1.0)
        row.update(info)
        if not row["touched"]:
            row["selected"] = info["status"] == "ready" and row["volume"] > 0
        row["selected"] &= info["eligible"]
        if row["volume"] == 0 and info["eligible"]:
            row["hint"] = "当前音量为 0，默认不选"
        self.progress = (index + 1) / len(self.rows)
        self.changed.emit()

    @Slot(int, bool)
    def select(self, index, selected):
        if self.phase not in ("choose", "scan") or not 0 <= index < len(self.rows):
            return
        row = self.rows[index]
        if row["eligible"] or row["status"] == "pending":
            row.update(selected=selected, touched=True)
            self.changed.emit()

    @Slot(bool)
    def selectAll(self, selected):
        if self.phase != "choose":
            return
        for row in self.rows:
            if row["eligible"]:
                row.update(selected=selected, touched=True)
        self.changed.emit()

    @Slot()
    def start(self):
        if self.phase != "choose":
            return
        selected = [dict(row) for row in self.rows if row["selected"] and row["eligible"]]
        if not selected:
            return
        self.phase, self.progress = "prepare", 0
        self.message = "正在匹配音量…"
        self.changed.emit()
        cancel, generation = self.cancel_event, self.generation

        def prepare():
            values, errors, limited = {}, [], 0
            for index, row in enumerate(selected):
                check_cancel(cancel)
                self._post((generation, self._progress,
                            (index, len(selected), 0, f"正在匹配：{row['title']}")))
                try:
                    if fingerprint(row["path"]) != row["key"]:
                        raise ValueError("文件已改变，请重新检查")
                    info, volume = self.cache.prepare(row["path"], row["volume_target"], cancel,
                        lambda part, i=index, title=row["title"]:
                            self._post((generation, self._progress,
                                        (i, len(selected), part, f"正在匹配：{title}"))))
                    values[row["path"]] = {"volume": volume, "key": info["key"]}
                    limited += info.get("limited", False)
                except Cancelled:
                    raise
                except Exception:
                    errors.append(row["path"])
            check_cancel(cancel)
            return {"values": values, "errors": errors, "limited": limited}

        def finished(result):
            if generation != self.generation:
                return
            if "error" in result:
                self.phase = "choose"
                self.message = "匹配失败，请重试"
            else:
                self.matched.emit(result)
            self.changed.emit()

        self._submit(prepare, finished)

    def complete(self, count, failed, limited):
        self.phase, self.progress = "done", 1
        self.result_count = count
        self.message = f"已匹配 {count} 个素材，可在素材预览下方继续调整。"
        if limited:
            self.message += f" {limited} 个素材为避免失真，已限制放大量。"
        if failed:
            self.message += f" {failed} 个素材未能匹配，已保留原音量。"
        self.changed.emit()

    def ensure(self, path, volume, callback):
        if path in self._preparing:
            self._preparing[path].append((volume, callback))
            return
        self._preparing[path] = [(volume, callback)]
        cancel = threading.Event()
        self._manual_events[path] = cancel
        self.manualChanged.emit()

        def task():
            _, actual = self.cache.prepare(path, MAX_VOLUME, cancel, manual=True)
            return {"volume": actual}

        def finished(result):
            callbacks = self._preparing.pop(path, [])
            self._manual_events.pop(path, None)
            self.manualChanged.emit()
            if "error" in result:
                self.failed.emit("无法准备放大播放：" + result["error"])
            else:
                for requested, ready in callbacks:
                    ready(min(requested, result["volume"]))

        self._submit(task, finished)

    @Slot()
    def cancel(self):
        self.cancel_event.set()
        self.cancel_event = threading.Event()
        self.generation += 1
        self.phase = "idle"
        self.changed.emit()

    def close(self):
        self.closed = True
        self.cancel()
        for event in self._manual_events.values():
            event.set()
        self.timer.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        wait(list(self.jobs), timeout=3)
