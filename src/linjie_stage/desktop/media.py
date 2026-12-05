"""后台扫描与媒体缩略图。解码不在 GUI 线程运行。"""

import json
from concurrent.futures import ThreadPoolExecutor, wait
from os.path import normcase
from pathlib import Path

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImageReader

from linjie_stage.stage.document import ShowDocument, write_json
from linjie_stage.stage.media import (
    CONVERTED_IMAGES,
    MEDIA_EXTENSIONS,
    fingerprint,
    media_kind,
    natural_name,
    scan_directory,
)

READ_ERROR = "无法读取：文件可能损坏、未复制完成或编码不支持"


def inspect_media(path: str, cache: Path, key: str) -> dict | None:
    try:
        if fingerprint(path) != key:
            return None
    except OSError:
        return None
    cache.mkdir(parents=True, exist_ok=True)
    info_file = cache / f"{key}.json"
    if info_file.exists():
        try:
            info = json.loads(info_file.read_text(encoding="utf-8"))
            if not info.get("thumbnail") or Path(info["thumbnail"]).exists():
                return info
        except (OSError, ValueError):
            pass
    info = {"duration": 0, "thumbnail": "", "display": path, "error": ""}
    try:
        kind = media_kind(path)
        suffix = Path(path).suffix.lower()
        image = None
        if kind == "image":
            if suffix in {".svg", ".svgz"}:
                reader = QImageReader(path)
                size = reader.size()
                if size.isValid():
                    info["width"], info["height"] = size.width(), size.height()
                    reader.setScaledSize(size.scaled(QSize(320, 180), Qt.KeepAspectRatio))
                thumb = cache / f"{key}.png"
                if not reader.read().save(str(thumb)):
                    raise ValueError("无法读取 SVG")
                info["thumbnail"] = str(thumb)
            else:
                from PIL import Image, ImageOps
                from pillow_heif import register_heif_opener

                # Keep Pillow's format detection (also for files with a renamed extension).
                register_heif_opener()
                with Image.open(path) as original:
                    image = ImageOps.exif_transpose(original).convert("RGBA")
                info["width"], info["height"] = image.size
                if suffix in CONVERTED_IMAGES or not QImageReader(path).canRead():
                    display = cache / f"{key}-display.png"
                    image.save(display)
                    info["display"] = str(display)
        else:
            import av

            # Thumbnail workers need FFmpeg only on a cache miss. In particular,
            # opening the desktop must not load a second media backend on the GUI thread.
            av.logging.restore_default_callback()
            with av.open(path, timeout=8) as container:
                info["duration"] = int((container.duration or 0) / 1000)
                video = next(iter(container.streams.video), None)
                audio = next(iter(container.streams.audio), None)
                info["codec"] = "/".join(
                    stream.codec_context.name for stream in (video, audio) if stream
                )
                stream = audio if kind == "audio" else video or audio
                if stream is None:
                    raise ValueError("没有可播放的音视频轨道")
                stream.codec_context.thread_count = 1
                streams = (stream, video) if kind == "audio" and video else (stream,)
                for frame in container.decode(*streams):
                    if isinstance(frame, av.VideoFrame):
                        image = frame.to_image()
                        info["width"], info["height"] = image.size
                        if stream == video:
                            break
                    else:
                        break
                else:
                    raise ValueError("无法解码音视频帧")
        if image:
            image.thumbnail((320, 180))
            thumb = cache / f"{key}.png"
            image.save(thumb)
            info["thumbnail"] = str(thumb)
    except Exception:
        info["error"] = READ_ERROR
    try:
        if fingerprint(path) != key:
            return None
    except OSError:
        return None
    if not info["error"]:
        write_json(info_file, info)
    return info


class MediaRows(QAbstractListModel):
    MediaRole = Qt.UserRole + 1

    def __init__(self, parent, role_name=b"media"):
        super().__init__(parent)
        self._role_name = role_name
        self._paths = []
        self._rows = {}

    def roleNames(self):
        return {self.MediaRole: self._role_name}

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self._paths)

    def data(self, index, role):
        if role == self.MediaRole and index.isValid():
            return self._rows[self._paths[index.row()]]
        return None

    def update(self, rows):
        old_rows = self._rows
        if not old_rows or not rows:
            if rows != old_rows:
                self.beginResetModel()
                self._rows = rows
                self._paths = list(rows)
                self.endResetModel()
            return

        root = QModelIndex()
        for index in reversed(range(len(self._paths))):
            path = self._paths[index]
            if path not in rows:
                self.beginRemoveRows(root, index, index)
                del self._paths[index]
                del old_rows[path]
                self.endRemoveRows()
        for index, (path, row) in enumerate(rows.items()):
            if path not in old_rows:
                self.beginInsertRows(root, index, index)
                self._paths.insert(index, path)
                old_rows[path] = row
                self.endInsertRows()
                continue
            if self._paths[index] != path:
                previous = self._paths.index(path, index + 1)
                self.beginMoveRows(root, previous, previous, root, index)
                self._paths.insert(index, self._paths.pop(previous))
                self.endMoveRows()
            if old_rows[path] != row:
                old_rows[path] = row
                item = self.index(index)
                self.dataChanged.emit(item, item, [self.MediaRole])


class MediaCatalog(QObject):
    sourcesChanged = Signal()
    availabilityChanged = Signal()
    presentationChanged = Signal()

    def __init__(self, document: ShowDocument, directory: Path):
        super().__init__()
        self.document = document
        self.cache = directory / "thumbs"
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="media")
        self.scanner = ThreadPoolExecutor(max_workers=1, thread_name_prefix="media-scan")
        self.entries = {}
        self.library_paths = set()
        self.model = MediaRows(self)
        self.sources = []
        self.unavailable_cues = set()
        self.busy = False
        self.closed = False
        self.again = False
        self.dirty = False
        self.jobs = {}
        self.pending = set()
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self._start_scan)
        self.timer.start()
        self.poll = QTimer(self)
        self.poll.setInterval(100)
        self.poll.timeout.connect(self._completed)
        self.poll.start()
        QTimer.singleShot(0, self.refresh)

    def _completed(self):
        # GUI 主动取回结果；后台线程不发 Qt 信号，也不操作文档或界面。
        for future, callback in list(self.jobs.items()):
            if future.done():
                self.jobs.pop(future)
                try:
                    result = future.result()
                except Exception as error:
                    result = {"job_error": str(error)}
                if not self.closed:
                    callback(result)
        if self.dirty:
            self.dirty = False
            self._publish()

    def refresh(self):
        self._publish()
        if self.busy:
            self.again = True
        else:
            self._start_scan()

    def _start_scan(self):
        if self.closed or self.busy:
            return
        self.busy = True
        show = self.document.show.model_copy(deep=True)

        def scan():
            library = {p for p in show.library if Path(p).suffix.lower() in MEDIA_EXTENSIONS}
            sources, remembered = [], {}
            for source in show.sources:
                files, error = scan_directory(source.path)
                excluded = {normcase(path) for path in source.excluded}
                known = {
                    normcase(path): path
                    for path in (*source.files, *files)
                    if Path(path).suffix.lower() in MEDIA_EXTENSIONS
                }
                all_files = sorted((known[k] for k in known.keys() - excluded), key=str.casefold)
                remembered[source.id] = all_files
                library.update(str(Path(source.path) / f) for f in all_files)
                sources.append(
                    {
                        "id": source.id,
                        "path": source.path,
                        "name": Path(source.path).name or source.path,
                        "error": error,
                    }
                )
            paths = library | {c.path for c in show.flat() if c.path}
            if show.standby:
                paths.add(show.standby)
            entries = {}
            for path in paths:
                available, key, error = True, "", ""
                try:
                    key = fingerprint(path)
                except (FileNotFoundError, NotADirectoryError):
                    available = False
                except OSError:
                    error = "无法访问文件"
                if key and Path(path).suffix.lower() not in MEDIA_EXTENSIONS:
                    error = "不支持的文件格式"
                entries[path] = {
                    "path": path,
                    "name": Path(path).name,
                    "kind": media_kind(path),
                    "available": available,
                    "key": key,
                    "error": error,
                }
            return {
                "entries": entries,
                "library": library,
                "sources": sources,
                "remembered": remembered,
            }

        self.jobs[self.scanner.submit(scan)] = self._scanned

    def _scanned(self, result):
        self.busy = False
        if self.again:
            self.again = False
            self._start_scan()
            return
        if "job_error" not in result:
            self.document.remember_sources(result["remembered"])
            for path, entry in result["entries"].items():
                old = self.entries.get(path, {})
                if entry["key"] and old.get("key") == entry["key"]:
                    entry.update(old)
                self._schedule_check(path, entry)
            self.dirty |= (
                self.entries != result["entries"] or self.library_paths != result["library"]
            )
            self.entries = result["entries"]
            self.library_paths = result["library"]
            if self.sources != result["sources"]:
                self.sources = result["sources"]
                self.sourcesChanged.emit()

    def _schedule_check(self, path, entry):
        key = entry["key"]
        job = path, key
        if not key or entry["error"] or "duration" in entry or job in self.pending:
            return
        self.pending.add(job)
        future = self.executor.submit(inspect_media, path, self.cache, key)
        self.jobs[future] = lambda info: self._inspected(path, key, info)

    def _inspected(self, path, key, info):
        self.pending.discard((path, key))
        entry = self.entries.get(path)
        if info is not None and entry and entry["key"] == key:
            entry.update({"error": "无法检查文件"} if "job_error" in info else info)
            self.dirty = True

    def _publish(self):
        rows = {}
        titles = {cue.path: cue.name for cue in self.document.show.assets if cue.name}
        for path in self.library_paths:
            entry = self.entries[path]
            thumbnail = entry.get("thumbnail")
            rows[path] = {
                **entry,
                "title": titles.get(path, entry["name"]),
                "thumbnail": QUrl.fromLocalFile(thumbnail).toString() if thumbnail else "",
                "ready": "duration" in entry and not entry["error"],
            }
        self.model.update(
            dict(
                sorted(
                    rows.items(),
                    key=lambda item: (
                        item[1]["available"] and not item[1]["error"],
                        natural_name(item[1]["name"]),
                        item[0].casefold(),
                        item[0],
                    ),
                )
            )
        )
        unavailable = {
            cue.id
            for cue in self.document.show.flat()
            if (entry := self.entries.get(cue.path)) and (not entry["available"] or entry["error"])
        }
        if self.unavailable_cues != unavailable:
            self.unavailable_cues = unavailable
            self.availabilityChanged.emit()
        self.presentationChanged.emit()

    def display_path(self, path):
        default = "" if Path(path).suffix.lower() in CONVERTED_IMAGES else path
        return self.entries.get(path, {}).get("display", default)

    def close(self):
        self.closed = True
        self.timer.stop()
        self.poll.stop()
        self.scanner.shutdown(wait=False, cancel_futures=True)
        self.executor.shutdown(wait=False, cancel_futures=True)

    def wait(self, timeout=5):
        wait(list(self.jobs), timeout=timeout)
