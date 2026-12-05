"""界面门面：把 Qt 操作转换为舞台业务或互动服务调用。"""

import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImageReader
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QFileDialog

from linjie_stage.stage.document import ShowDocument
from linjie_stage.stage.media import IMAGE_EXTENSIONS, MEDIA_FILTER, media_kind, natural_name
from linjie_stage.stage.models import Cue, PlaybackOverrides, RundownEntry
from linjie_stage.stage.rundown import step

from .audio_levels import AudioMatch
from .file_picker import MediaPicker
from .media import MediaCatalog, MediaRows
from .output import OutputGuard
from .playback import Playback
from .powerpoint import PowerPoint
from .raffles import RaffleDesk
from .service import InteractionClient
from .settings import Settings
from .slides import SLIDE_EXTENSIONS, SLIDE_FILTER, SlideImageImporter
from .task_view import TaskViewGuard
from .voting import PollDesk


class Controller(QObject):
    changed = Signal()
    rundownChanged = Signal()
    mediaSourcesChanged = Signal()
    playbackChanged = Signal()
    previewChanged = Signal()
    audioDevicesChanged = Signal()
    interactionChanged = Signal()
    toast = Signal(str)
    danmaku = Signal(dict)
    resetChanged = Signal()
    shutdownChanged = Signal()

    def __init__(self, directory: Path):
        super().__init__()
        self.directory = directory
        self._reset_state = {"busy": False, "phase": "", "progress": -1.0}
        self._reset_task = None
        self._shutdown_state = {"busy": False, "finished": False, "phase": "", "progress": -1.0}
        self.document = ShowDocument(directory / "show.json")
        self.settings = Settings(directory)
        self.audio_match = AudioMatch(directory, self)
        self.audio_match.matched.connect(self._apply_audio_match)
        self.audio_match.failed.connect(self.toast)
        self.audio_match.failed.connect(self.changed)
        self.audio_match.manualChanged.connect(self.changed)
        self._volume_revision = 0
        self._play_revision = 0
        self._preview_revision = 0
        self._audio_undo = None
        self.slide_importer = SlideImageImporter(directory, self)
        self.slide_importer.changed.connect(self.changed)
        self.slide_importer.failed.connect(self.toast)
        self.slide_importer.ready.connect(self._save_standby_image)
        self.show_state = "ready"
        self._ppt_mode = False
        self._ppt_on_screen = False
        self._ppt_enter_pending = False
        self._ppt_anchor = ""
        self._ppt_overlay = self._ppt_previous_overlay = ""
        self.ppt = PowerPoint(directory, self)
        self.ppt.changed.connect(self._ppt_changed)
        self.ppt.shown.connect(self._ppt_shown)
        self.ppt.ended.connect(self._ppt_ended)
        self.ppt.failed.connect(self._ppt_failed)
        self.ppt.updated.connect(lambda: self.toast.emit("主 PPT 已同步外部修改"))
        self.player = Playback(honor_end_modes=True)
        self.player.ready.connect(self._media_ready)
        self.preview_player = Playback()
        self.player.media_resolver = self.audio_match.cache.resolve
        self.preview_player.media_resolver = self.audio_match.cache.resolve
        self._preview_device_id = self.settings.data.get("preview_audio_device", "")
        self.media_devices = QMediaDevices(self)
        self.media_devices.audioOutputsChanged.connect(self._refresh_audio_outputs)
        self.preview_player.set_device_id(self._preview_device_id)
        self.catalog = MediaCatalog(self.document, directory)
        self.rundown_model = MediaRows(self, b"entry")
        self.rundownChanged.connect(self._publish_rundown)
        self.catalog.presentationChanged.connect(self.rundownChanged)
        self.catalog.sourcesChanged.connect(self.mediaSourcesChanged)
        self.player.image_resolver = self.catalog.display_path
        self.preview_player.image_resolver = self.catalog.display_path
        self.preview_player.changed.connect(self.previewChanged)
        self.preview_player.error.connect(self.toast)
        self.player.changed.connect(self.playbackChanged)
        self.player.error.connect(self.toast)
        self.player.ended.connect(self._ended)
        self.selected_id = ""
        self.selected_entry_id = ""
        self.current_id = ""
        self.group_link = {}
        self.qr_visible = False
        self.qr_file = directory / self.settings.data.get("qr_file", "group-qr.png")
        self.qr_path = ""
        self.qr_url = ""
        if QImageReader(str(self.qr_file)).canRead():
            self.qr_url = QUrl.fromLocalFile(str(self.qr_file)).toString()
            source = self.settings.data.get("qr_source", "")
            self.qr_path = source if source and Path(source).is_file() else str(self.qr_file)
        self.output_window = None
        self.control_window = None
        self.output_guard = None
        self._output_screen = None
        self.output_active = False
        self.task_view_guard = TaskViewGuard(self)
        self.task_view_guard.blocked.connect(lambda: self.toast.emit(
            "舞台输出期间已拦截 Win+Tab，请用 Alt+Tab 切换软件"
        ), Qt.ConnectionType.QueuedConnection)
        self._selected_screen = None
        self._output_device_id = ""
        self.raffle_stage = None
        self.poll_stage = None
        self.raffles = []
        self.groups_seen = []
        self.bot_state = "stopped"
        self.comments_enabled = True
        self._last_go = 0
        self.service = InteractionClient(self.settings)
        self.service.event.connect(self._event)
        self.service.status.connect(self._bot_state)
        self.service.error.connect(self.toast)
        self.service.rafflesChanged.connect(self._raffles)
        self.raffle_desk = RaffleDesk(self.service, self.toast)
        self.poll_desk = PollDesk(self.service, self.toast)
        QGuiApplication.instance().screenRemoved.connect(self._screen_removed)
        QGuiApplication.instance().screenAdded.connect(self._screen_added)
        for screen in QGuiApplication.screens():
            screen.geometryChanged.connect(self._screens_changed)
        self._sync_standby()
        self._publish_rundown()
        QTimer.singleShot(0, self.preloadPpt)

    def preloadPpt(self):
        path = self.document.show.main_slides
        if path and Path(path).is_file():
            self.ppt.load(path)

    @Slot()
    def clearCache(self):
        from .cache import request_reset

        if self._reset_state["busy"] or self._shutdown_state["busy"]:
            return
        show = self.document.show
        originals = [c.path for c in show.assets] + list(show.library)
        originals += [show.main_slides, show.standby_source,
                      self.settings.data.get("qr_source", "")]
        originals += [source.path for source in show.sources]
        request_reset(self.directory, originals)
        self._reset_state = {"busy": True, "phase": "正在停止播放…", "progress": -1.0}
        self.resetChanged.emit()
        QTimer.singleShot(150, self._start_reset)

    @Property("QVariantMap", notify=resetChanged)
    def resetState(self):
        return self._reset_state

    @Property("QVariantMap", notify=shutdownChanged)
    def shutdownState(self):
        return self._shutdown_state

    def _start_reset(self):
        from .cache import ResetTask

        self.close()
        self._reset_state["phase"] = "正在清理软件数据…"
        self.resetChanged.emit()
        self._reset_task = ResetTask(self.directory, self.catalog, self)
        self._reset_task.progress.connect(self._reset_progress)
        self._reset_task.completed.connect(self._reset_complete)
        self._reset_task.start()

    def _reset_progress(self, progress):
        self._reset_state["progress"] = progress
        self.resetChanged.emit()

    def _reset_complete(self, error):
        # Shutdown is already complete; restart also completes locked-file cleanup.
        self.reset_requested = True
        self._reset_state["phase"] = "正在重新启动…" if not error else "正在重新启动并完成清理…"
        self._reset_state["progress"] = 1.0
        self.resetChanged.emit()
        QTimer.singleShot(300, QGuiApplication.quit)

    def start_service(self):
        if getattr(self, "_closed", False) or self._shutdown_state["busy"]:
            return
        enabled = bool(self.settings.data.get("app_id") and self._bot_secret())
        self.service.start(enabled, automatic=enabled)

    def _bot_secret(self):
        try:
            return self.settings.secret("app_secret")
        except (OSError, ValueError):
            return ""

    def _sync_standby(self):
        self.player.standby_path = self.document.show.standby
        self.player.standby_volume = self.document.show.standby_volume
        if self.show_state in ("ready", "finished") and not self._ppt_mode:
            self.player.idle()

    def _commit(self):
        self.document.commit()
        found = self.document.show.resolve(self.current_id)
        if found:
            self.player.update_cue(found.model_copy(update={"id": self.current_id}))
        selected = self._selected_cue()
        if selected:
            self.preview_player.update_cue(selected.model_copy(update={"fade": 0}))
        self._sync_standby()
        self.changed.emit()
        self.rundownChanged.emit()
        self.playbackChanged.emit()
        self.catalog.refresh()

    @Property("QVariantList", notify=rundownChanged)
    def rows(self):
        result = []
        for index, item in enumerate(self.document.show.order):
            cue = self.document.show.resolve(item.id)
            entry = self.catalog.entries.get(cue.path, {})
            result.append(
                {
                    "id": item.id,
                    "assetId": cue.id,
                    "path": cue.path,
                    "title": cue.title,
                    "number": f"{index + 1:02}",
                    "mode": cue.mode,
                    "thumbnail": QUrl.fromLocalFile(entry["thumbnail"]).toString()
                    if entry.get("thumbnail")
                    else "",
                    "mediaKind": entry.get("kind", "video"),
                    "available": entry.get("available", True) and not entry.get("error"),
                }
            )
        return result

    @Property(QObject, constant=True)
    def library(self):
        return self.catalog.model

    def _publish_rundown(self):
        self.rundown_model.update({row["id"]: row for row in self.rows})

    @Property(QObject, constant=True)
    def rundown(self):
        return self.rundown_model

    @Property("QVariantList", notify=mediaSourcesChanged)
    def mediaSources(self):
        return self.catalog.sources

    @Property(QObject, constant=True)
    def raffleDesk(self):
        return self.raffle_desk

    @Property(QObject, constant=True)
    def pollDesk(self):
        return self.poll_desk

    @Property(str, notify=interactionChanged)
    def pollPageUrl(self):
        if not self.service.ready:
            return ""
        return f"http://127.0.0.1:{self.service.port}/stage/voting/index.html"

    @Property(str, notify=interactionChanged)
    def rafflePageUrl(self):
        if not self.service.ready:
            return ""
        return f"http://127.0.0.1:{self.service.port}/stage/raffle/index.html?only=raffle"

    @Property("QVariantMap", notify=changed)
    def selected(self):
        cue = self._selected_cue()
        if cue:
            return {
                **cue.model_dump(),
                "kind": "cue",
                "mediaKind": media_kind(cue.path),
                "title": cue.title,
                "entryId": self.selected_entry_id,
                "volumeBusy": cue.path in self.audio_match._preparing,
            }
        return {"kind": "none", "id": "", "title": ""}

    def _selected_cue(self):
        if self.selected_entry_id:
            return self.document.show.resolve(self.selected_entry_id)
        return self.document.show.find(self.selected_id)

    @Property(QObject, constant=True)
    def audioMatch(self):
        return self.audio_match

    @Slot()
    def openAudioMatch(self):
        items = []
        for path in sorted(self.document.library_paths(),
                           key=lambda p: (natural_name(Path(p).name), p.casefold(), p)):
            if media_kind(path) == "image":
                continue
            cue = next((c for c in self.document.show.assets if c.path == path), None)
            items.append({"path": path, "title": cue.title if cue else Path(path).stem,
                          "volume": cue.volume if cue else 1.0, "kind": media_kind(path)})
        self._audio_undo = None
        self.audio_match.open(items)

    @Slot()
    def startAudioMatch(self):
        if self.show_state == "running" and self.player.playing and not self._ppt_mode:
            self.toast.emit("请先暂停当前素材，再匹配音量")
            return
        self.audio_match.start()

    def _apply_audio_match(self, result):
        from linjie_stage.stage.media import fingerprint

        if self.show_state == "running" and self.player.playing and not self._ppt_mode:
            self.audio_match.phase = "choose"
            self.audio_match.message = "当前正在播放，请暂停后重新开始匹配"
            return
        show, count, failed = self.document.show, 0, len(result["errors"])
        undo = {"assets": {}, "entries": {}, "standby": show.standby_volume}
        paths = self.document.library_paths()
        for path, matched in result["values"].items():
            try:
                if path not in paths or fingerprint(path) != matched["key"]:
                    failed += 1
                    continue
            except OSError:
                failed += 1
                continue
            cue = show.asset(path)
            undo["assets"][cue.id] = cue.volume
            cue.volume = matched["volume"]
            for entry in show.order:
                if entry.asset_id == cue.id and entry.overrides.volume != 0:
                    undo["entries"][entry.id] = entry.overrides.volume
                    entry.overrides.volume = None
            if show.standby == path:
                show.standby_volume = cue.volume
            count += 1
        self._audio_undo = undo if count else None
        self._commit()
        self.audio_match.complete(count, failed, result["limited"])

    @Slot()
    def undoAudioMatch(self):
        if not self._audio_undo:
            return
        show, undo = self.document.show, self._audio_undo
        for cue_id, volume in undo["assets"].items():
            cue = show.find(cue_id)
            if cue:
                cue.volume = volume
        for entry_id, volume in undo["entries"].items():
            entry = show.entry(entry_id)
            if entry:
                entry.overrides.volume = volume
        show.standby_volume = undo["standby"]
        self._audio_undo = None
        self._commit()
        self.audio_match.message = "已恢复匹配前的音量。"
        self.audio_match.changed.emit()

    @Property(bool, notify=changed)
    def canUndoAudioMatch(self):
        return self._audio_undo is not None

    def _prepare_cue_audio(self, cue, entry_id, done):
        """Rebuild a missing playback copy after moving a show or clearing caches."""
        if (media_kind(cue.path) == "image"
                or cue.volume <= self.audio_match.cache.resolve(cue.path)[1]):
            return False
        self.toast.emit("正在准备放大播放，完成后会自动继续")

        def prepared(actual):
            if getattr(self, "_closed", False):
                return
            current = (self.document.show.resolve(entry_id) if entry_id
                       else self.document.show.find(cue.id))
            if not current or current.path != cue.path or current.volume != cue.volume:
                return
            if actual != current.volume:
                if entry_id:
                    self.document.show.entry(entry_id).overrides.volume = actual
                else:
                    self.document.show.find(cue.id).volume = actual
                self.document.commit()
            done()

        self.audio_match.ensure(cue.path, cue.volume, prepared)
        return True

    @Property(QObject, constant=True)
    def previewPlayer(self):
        return self.preview_player

    @Property("QVariantMap", notify=previewChanged)
    def previewPlayback(self):
        return {
            "playing": self.preview_player.playing,
            "position": self.preview_player.position,
            "duration": self.preview_player.duration,
            "layers": self.preview_player.layers,
        }

    @Property("QVariantMap", notify=playbackChanged)
    def playback(self):
        found = self.document.show.resolve(self.current_id)
        next_entry = step(self.document.show, self.current_id)
        next_cue = self.document.show.resolve(next_entry.id) if next_entry else None
        output = self.player.output
        if self._ppt_mode:
            output = ("black" if self._ppt_overlay == "black" else
                      output if self._ppt_overlay == "standby" else "ppt")
        title = ("PPT放映中" if self._ppt_mode else "准备就绪" if self.show_state == "ready"
                 else "演出完成" if self.show_state == "finished"
                 else found.title if found else "准备就绪")
        return {
            "currentId": self.current_id,
            "title": title,
            "next": next_cue.title if next_cue else "—",
            "playing": self.player.playing,
            "fault": self.player.fault,
            "position": self.player.position,
            "duration": self.player.duration,
            "volume": self.player.master_volume,
            "muted": self.player.muted,
            "output": output,
            "state": self.show_state,
            "ppt": self._ppt_mode,
            "pptVisible": self._ppt_on_screen and self._ppt_overlay != "standby",
            "progressEnabled": (not self._ppt_mode and self.show_state == "running"
                                and output == "show" and self.player.duration > 0),
            "layers": self.player.layers,
        }

    @Property(QObject, constant=True)
    def pptPlayer(self):
        return self.ppt

    @Property(bool, notify=playbackChanged)
    def pptMode(self):
        return self._ppt_mode

    @Property("QVariantMap", notify=changed)
    def pptInfo(self):
        return {"slides": self.ppt.rows, "index": self.ppt.index, "click": self.ppt.click,
                "busy": self.ppt.busy, "ready": self.ppt.ready, "aspect": self.ppt.aspect,
                "media": getattr(self.ppt, "media", [])}

    @Slot(int, int, str, int)
    def pptMediaControl(self, slide_id, shape_id, operation, value):
        if self._ppt_mode and not self._ppt_overlay:
            self.ppt.control_media(slide_id, shape_id, operation, value)

    def _ppt_changed(self):
        self.changed.emit()
        self.playbackChanged.emit()

    def _ppt_shown(self):
        if not self._ppt_enter_pending:
            self.ppt.set_active(False)
            return
        self._ppt_enter_pending = False
        self.player.suspend()
        self._ppt_mode = self._ppt_on_screen = True
        self._ppt_overlay = ""
        self.changed.emit()
        self.playbackChanged.emit()

    def _ppt_failed(self, message):
        self._ppt_enter_pending = False
        if self._ppt_mode and not self.ppt.ready:
            self._ppt_mode = self._ppt_on_screen = False
            self._ppt_overlay = ""
            self.player.set_output("standby")
        self.toast.emit(message)
        self.playbackChanged.emit()

    def _media_ready(self):
        if not self._ppt_mode:
            self._ppt_on_screen = False
            self.playbackChanged.emit()

    @Slot()
    def loadPptPreview(self):
        if not self.ppt.rows or self.ppt.path != self.document.show.main_slides:
            self.ppt.load(self.document.show.main_slides)

    @Slot()
    def enterPpt(self):
        self.showPptSlide(0)

    @Slot(int)
    def showPptSlide(self, index):
        self._play_revision += 1
        if not self._ppt_mode:
            self._ppt_anchor = self.current_id
        self._ppt_enter_pending = True
        if not self.ppt.load(self.document.show.main_slides, show=True, slide=index):
            self._ppt_enter_pending = False

    @Slot()
    def pptNext(self):
        if self._ppt_mode:
            self.ppt.navigate(1)

    @Slot()
    def pptPrevious(self):
        if self._ppt_mode:
            self.ppt.navigate(-1)

    def _leave_ppt(self):
        self._ppt_enter_pending = False
        self.ppt.set_active(False)
        self._ppt_mode = False
        self._ppt_overlay = ""
        self.changed.emit()

    def _finish_show(self):
        self._play_revision += 1
        self._leave_ppt()
        self.show_state = "finished"
        self._ppt_on_screen = False
        self.player.idle()
        self.playbackChanged.emit()

    def _ppt_ended(self):
        if self._ppt_mode and not self._ppt_overlay:
            self._finish_show()

    @Property("QVariantList", notify=changed)
    def screens(self):
        return [
            {"name": f"{i + 1} · {s.name()}  {s.size().width()} × {s.size().height()}", "index": i}
            for i, s in enumerate(QGuiApplication.screens())
            if s in self._eligible_screens()
        ]

    def _eligible_screens(self):
        control = (
            self.control_window.screen()
            if self.control_window
            else (QGuiApplication.primaryScreen())
        )
        return [
            s
            for s in QGuiApplication.screens()
            if s != control and (not control or s.geometry() != control.geometry())
        ]

    @Property(int, notify=changed)
    def outputScreenIndex(self):
        screens = self._eligible_screens()
        return screens.index(self._selected_screen) if self._selected_screen in screens else -1

    @Property(int, notify=audioDevicesChanged)
    def outputAudioIndex(self):
        return next(
            (i for i, d in enumerate(self.audioDevices) if d["id"] == self._output_device_id), -1
        )

    @Property(bool, notify=changed)
    def outputReady(self):
        return self.outputScreenIndex >= 0 and (self._ppt_mode or self.outputAudioIndex >= 0)

    @Property("QVariantList", notify=audioDevicesChanged)
    def audioDevices(self):
        return [
            {"name": device.description(), "id": bytes(device.id()).hex()}
            for device in QMediaDevices.audioOutputs()
        ]

    @Property("QVariantList", notify=audioDevicesChanged)
    def previewAudioDevices(self):
        return [{"name": "系统默认输出", "id": ""}] + [
            {"name": device.description(), "id": bytes(device.id()).hex()}
            for device in QMediaDevices.audioOutputs()
        ]

    @Property(int, notify=audioDevicesChanged)
    def previewAudioDeviceIndex(self):
        return next(
            (
                i
                for i, device in enumerate(self.previewAudioDevices)
                if device["id"] == self._preview_device_id
            ),
            0,
        )

    def _refresh_audio_outputs(self):
        self.preview_player.set_device_id(self._preview_device_id)
        if self._output_device_id and self.outputAudioIndex < 0:
            self._output_device_id = ""
            if self.output_active:
                self.outputClosed()
                self.toast.emit("声音输出设备已断开，已收回输出")
        elif self.output_active:
            self.player.set_device_id(self._output_device_id)
        self.audioDevicesChanged.emit()
        self.changed.emit()

    @Slot(int)
    def previewAudioDevice(self, index):
        devices = self.previewAudioDevices
        if 0 <= index < len(devices):
            self._preview_device_id = devices[index]["id"]
            self.settings.data["preview_audio_device"] = self._preview_device_id
            self.settings.save()
            self._refresh_audio_outputs()

    @Property(bool, notify=changed)
    def outputActive(self):
        return self.output_active

    @Property("QVariantMap", notify=interactionChanged)
    def interaction(self):
        return {
            "state": self.bot_state,
            "link": self.group_link
            if self.bot_state == "connected"
            and self.group_link.get("bot") == self.settings.data.get("app_id")
            else {},
            "raffles": self.raffles,
            "stage": self.raffle_stage,
            "poll": self.poll_stage,
            "comments": self.comments_enabled,
            "groups": self.groups_seen,
        }

    @Property("QVariantMap", constant=True)
    def credentials(self):
        return {
            "appId": self.settings.data.get("app_id", ""),
            "secret": self._bot_secret(),
        }

    @Property("QVariantMap", constant=True)
    def primaryWorkArea(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        return {"width": area.width(), "height": area.height()}

    @Property(float, notify=changed)
    def outputAspect(self):
        if self._selected_screen not in self._eligible_screens():
            return 16 / 9
        size = self._selected_screen.size()
        return size.width() / max(1, size.height())

    @Property("QVariantMap", notify=changed)
    def preferences(self):
        return {
            "qrUrl": self.qr_url,
            "qrPath": self.qr_path,
            "qrVisible": self.qr_visible,
            "groups": "\n".join(self.settings.data.get("groups", [])),
            "standby": Path(self.document.show.standby).name,
            "mainSlidesPath": self.document.show.main_slides,
            "standbySource": self.document.show.standby_source or self.document.show.standby,
            "standbyBusy": self.slide_importer.busy,
        }

    @Slot(str)
    def select(self, item_id):
        entry = self.document.show.entry(item_id)
        cue = self.document.show.resolve(item_id) if entry else self.document.show.find(item_id)
        if not cue:
            return
        self._preview_revision += 1
        revision = self._preview_revision
        same = self.selected_id == cue.id and self.preview_player.cue is not None
        self.selected_id = cue.id
        self.selected_entry_id = entry.id if entry else ""
        self.changed.emit()
        def resume_preview():
            if (revision == self._preview_revision and self.selected_id == cue.id
                    and self.selected_entry_id == (entry.id if entry else "")):
                self.select(item_id)

        if self._prepare_cue_audio(cue, entry.id if entry else "", resume_preview):
            self.preview_player.reset()
            return
        if not same:
            self.preview_player.set_volume(0)
            self.preview_player.reset()
            self.preview_player.play(cue.model_copy(update={"fade": 0}), resume=False)
        else:
            self.preview_player.update_cue(cue.model_copy(update={"fade": 0}))

    @Slot(str)
    def toggleMediaSelection(self, path):
        cue = self._selected_cue()
        if not self.selected_entry_id and cue and cue.path == path:
            self.clearSelection()
        else:
            self.selectMedia(path)

    @Slot()
    def clearSelection(self):
        self.selected_id = self.selected_entry_id = ""
        self.preview_player.reset()
        self.changed.emit()

    @Slot(str)
    def selectMedia(self, path):
        if path not in self.document.library_paths():
            return
        cue = self.document.show.asset(path)
        self.document.commit()
        self.select(cue.id)

    @Slot()
    def togglePreview(self):
        if self.preview_player.cue:
            self.preview_player.set_volume(1)
            self.preview_player.pause()

    @Slot(float)
    def seekPreview(self, value):
        self.preview_player.seek(int(value))

    @Slot()
    def stopPreview(self):
        self._preview_revision += 1
        if self.preview_player.playing:
            self.preview_player.pause()

    @Slot()
    def importMedia(self):
        dialog = MediaPicker()
        if dialog.exec():
            self.document.add_media(dialog.paths)
            self.catalog.refresh()

    @Slot(str)
    def removeMedia(self, path):
        self.document.remove_media(path)
        self.document.prune_order()
        self._commit()

    @Slot()
    def clearMedia(self):
        self.document.clear_media()
        self.document.prune_order()
        self._commit()

    @Slot(str)
    def removeSource(self, source_id):
        self.document.show.sources[:] = [s for s in self.document.show.sources if s.id != source_id]
        self.document.prune_order()
        self._commit()

    @Slot(str)
    def relinkSource(self, source_id):
        source = next((s for s in self.document.show.sources if s.id == source_id), None)
        if not source:
            return
        folder = QFileDialog.getExistingDirectory(None, "选择素材文件夹的新位置", source.path)
        if not folder:
            return
        old, new = Path(source.path), Path(folder).resolve()

        def relocate(path):
            try:
                return str(new / Path(path).relative_to(old))
            except ValueError:
                return path

        for cue in self.document.show.assets:
            cue.path = relocate(cue.path)
        self.document.show.library = [relocate(p) for p in self.document.show.library]
        if self.document.show.standby:
            self.document.show.standby = relocate(self.document.show.standby)
        source.path = str(new)
        self._commit()

    @Slot()
    def replaceSelectedMedia(self):
        found = self.document.show.find(self.selected_id)
        if not found:
            return
        path, _ = QFileDialog.getOpenFileName(None, "替换素材", "", MEDIA_FILTER)
        if path:
            replacement_path = str(Path(path).resolve())
            replacement = next(
                (c for c in self.document.show.assets if c.path == replacement_path), None
            )
            if replacement is None:
                replacement = Cue(
                    **(self._selected_cue().model_dump(exclude={"id"}) | {"path": replacement_path})
                )
                self.document.show.assets.append(replacement)
            selected_entry = self.document.show.entry(self.selected_entry_id)
            for entry in self.document.show.order:
                if entry.asset_id == found.id and (
                    selected_entry is None or entry == selected_entry
                ):
                    if entry.asset_id != replacement.id:
                        entry.overrides = PlaybackOverrides()
                    entry.asset_id = replacement.id
            self.document.add_media([path])
            self.select(selected_entry.id if selected_entry else replacement.id)
            self._commit()

    @Slot("QVariantList")
    def importUrls(self, urls):
        paths = [QUrl(u).toLocalFile() for u in urls]
        self.document.add_media(paths)
        self.catalog.refresh()

    @Slot(str, int)
    def insertMedia(self, path, index):
        if path not in self.document.library_paths():
            return
        cue = self.document.show.asset(path)
        order = self.document.show.order
        index = max(0, min(index, len(order)))
        entry = RundownEntry(asset_id=cue.id)
        order.insert(index, entry)
        self._commit()
        self.select(entry.id)

    @Slot(str, int)
    def moveCue(self, cue_id, index):
        order = self.document.show.order
        entry = self.document.show.entry(cue_id)
        if not entry:
            return
        index = max(0, min(index, len(order)))
        previous = order.index(entry)
        order.remove(entry)
        if previous < index:
            index -= 1
        order.insert(index, entry)
        self._commit()
        self.select(entry.id)

    @Slot()
    def addSelectedOrAllMedia(self):
        cue = self._selected_cue()
        if cue and not self.selected_entry_id and cue.path in self.document.library_paths():
            self.document.show.order.append(RundownEntry(asset_id=cue.id))
            self._commit()
        else:
            self.addAllMedia()

    @Slot()
    def addAllMedia(self):
        paths = sorted(
            self.document.library_paths(),
            key=lambda p: (natural_name(Path(p).name), p.casefold(), p),
        )
        self.document.show.order.extend(
            RundownEntry(asset_id=self.document.show.asset(path).id) for path in paths
        )
        self._commit()

    @Slot(str, "QVariant")
    def edit(self, field, value):
        cue = self.document.show.find(self.selected_id) if field == "name" else self._selected_cue()
        if not cue or field not in {"name", "mode", "volume", "fade", "image_duration"}:
            return
        try:
            updated = Cue.model_validate(cue.model_dump() | {field: value})
        except ValueError:
            self.toast.emit("设置值无效")
            return
        if field == "volume":
            self._volume_revision += 1
            revision = self._volume_revision
            selected_id, entry_id = self.selected_id, self.selected_entry_id
            if (media_kind(cue.path) != "image"
                    and updated.volume > self.audio_match.cache.resolve(cue.path)[1]):
                self.toast.emit("正在准备放大播放…")

                def prepared(actual):
                    if (revision != self._volume_revision or selected_id != self.selected_id
                            or entry_id != self.selected_entry_id
                            or not self._selected_cue()
                            or self._selected_cue().path != cue.path):
                        return
                    if actual < updated.volume - 0.001:
                        self.toast.emit("为避免声音失真，已限制到可用的放大量")
                    self.edit("volume", actual)

                self.audio_match.ensure(cue.path, updated.volume, prepared)
                return
        entry = self.document.show.entry(self.selected_entry_id)
        if entry and field != "name":
            entry.overrides = entry.overrides.model_copy(update={field: getattr(updated, field)})
        else:
            original = self.document.show.find(self.selected_id)
            index = self.document.show.assets.index(original)
            self.document.show.assets[index] = updated
            if field != "name":
                for item in self.document.show.order:
                    if item.asset_id == cue.id:
                        setattr(item.overrides, field, None)
        self._commit()

    @Slot(str)
    def removeCue(self, cue_id):
        order = self.document.show.order
        entry = self.document.show.entry(cue_id)
        if entry:
            order.remove(entry)
            if self.selected_entry_id == cue_id:
                self.selected_entry_id = ""
            self._commit()

    @Slot()
    def clearRundown(self):
        self.document.show.order.clear()
        self.selected_entry_id = ""
        self._commit()

    @Slot(str)
    def playCue(self, cue_id):
        self._play_revision += 1
        revision = self._play_revision
        found = self.document.show.resolve(cue_id)
        if found and self.catalog.entries.get(found.path, {}).get("error"):
            self.toast.emit("素材无法读取，请检查文件或选择其他编码")
            return
        if not found:
            return
        def resume_play():
            if revision == self._play_revision:
                self.playCue(cue_id)

        if self._prepare_cue_audio(found, cue_id, resume_play):
            return
        was_ppt = self._ppt_mode
        previous_overlay = self._ppt_overlay
        self._leave_ppt()
        if self.player.play(found.model_copy(update={"id": cue_id})):
            self.show_state = "running"
            self.changed.emit()
            self.current_id = cue_id
            self.playbackChanged.emit()
        elif was_ppt:
            self._ppt_mode = True
            self._ppt_overlay = previous_overlay
            self.ppt.set_active(True)
            self.playbackChanged.emit()

    @Slot()
    def go(self):
        if time.monotonic() - self._last_go < 0.5:
            return
        self._last_go = time.monotonic()
        self._advance()

    def _advance(self):
        if self._ppt_mode:
            anchor = self._ppt_anchor
            following = step(self.document.show, anchor)
            if following:
                self.playCue(following.id)
            else:
                self._finish_show()
            return
        if self.show_state == "finished":
            return
        current = self.current_id if self.document.show.entry(self.current_id) else ""
        following = step(self.document.show, current)
        cue = self.document.show.resolve(current)
        if self.show_state == "running" and cue and cue.mode == "ppt":
            self.enterPpt()
        elif following is None:
            self._finish_show()
        else:
            self.playCue(following.id)

    @Slot()
    def previous(self):
        cue = step(self.document.show, self.current_id, -1)
        if cue:
            self.playCue(cue.id)

    def _ended(self, cue_id):
        if cue_id == self.current_id and not self._ppt_mode and self.show_state == "running":
            cue = self.document.show.resolve(cue_id)
            if cue and cue.mode in ("ppt", "next"):
                self._advance()

    @Slot()
    def pause(self):
        if not self._ppt_mode and self.show_state == "running":
            self.player.pause()

    @Slot()
    def restart(self):
        if self.current_id and not self._ppt_mode:
            self.playCue(self.current_id)

    @Slot(float)
    def seek(self, value):
        self.player.seek(int(value))

    @Slot(float)
    def volume(self, value):
        if not self._ppt_mode:
            self.player.set_volume(value)

    @Slot(int)
    def audioDevice(self, index):
        devices = self.audioDevices
        if 0 <= index < len(devices):
            self._output_device_id = devices[index]["id"]
            if self.output_active:
                self.player.set_device_id(self._output_device_id)
            self.audioDevicesChanged.emit()
            self.changed.emit()

    @Slot()
    def mute(self):
        if not self._ppt_mode:
            self.player.toggle_mute()

    @Slot()
    def standby(self):
        self._play_revision += 1
        if self._ppt_mode:
            if self._ppt_overlay == "standby":
                self._ppt_overlay = ""
                self.player.suspend()
                self.ppt.set_active(True)
            else:
                self._ppt_overlay = "standby"
                self.player.set_output("standby")
                self.ppt.set_active(False)
            self.playbackChanged.emit()
        elif self.show_state == "running":
            self.player.standby()
        else:
            self.player.idle()

    @Slot(str)
    def setOutput(self, mode):
        self._play_revision += 1
        self.player.set_output(mode)

    @Slot()
    def black(self):
        self._play_revision += 1
        if self._ppt_mode:
            if self._ppt_overlay == "black":
                self._ppt_overlay = self._ppt_previous_overlay
            else:
                self._ppt_previous_overlay = self._ppt_overlay
                self._ppt_overlay = "black"
            self.playbackChanged.emit()
        else:
            self.player.black()

    @Slot()
    def chooseQr(self):
        path, _ = QFileDialog.getOpenFileName(
            None, "选择群聊二维码", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if not path:
            return
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            self.toast.emit("图片读取失败，请重新选择")
            return
        # Alternate files so Qt sees a new URL and interrupted writes preserve the previous choice.
        name = "group-qr-b.png" if self.qr_file.name == "group-qr.png" else "group-qr.png"
        target = self.directory / name
        if not image.save(str(target), "PNG"):
            self.toast.emit("未能保存二维码图片")
            return
        self.settings.data["qr_file"] = name
        self.settings.data["qr_source"] = str(Path(path))
        self.settings.save()
        self.qr_file = target
        self.qr_path = self.settings.data["qr_source"]
        self.qr_url = QUrl.fromLocalFile(str(target)).toString()
        self.changed.emit()

    @Slot()
    def toggleQr(self):
        if not self.qr_url:
            return
        self.qr_visible = not self.qr_visible
        self.changed.emit()

    @Slot()
    def chooseMainSlides(self):
        path, _ = QFileDialog.getOpenFileName(
            None, "选择主幻灯片", self.document.show.main_slides, SLIDE_FILTER
        )
        if not path:
            return
        file = Path(path).resolve()
        if not file.is_file() or file.suffix.lower() not in SLIDE_EXTENSIONS:
            self.toast.emit("请选择有效的 PPT 文件")
            return
        self.document.show.main_slides = str(file)
        self.document.commit()
        if self._ppt_mode:
            self.showPptSlide(1)
        else:
            self.ppt.load(str(file))
        self.changed.emit()

    @Slot()
    def chooseStandby(self):
        if self.slide_importer.busy:
            return
        images = " ".join("*" + s for s in sorted(IMAGE_EXTENSIONS))
        slides = " ".join("*" + s for s in sorted(SLIDE_EXTENSIONS))
        path, _ = QFileDialog.getOpenFileName(
            None,
            "选择待机画面",
            self.document.show.standby_source,
            f"图片或幻灯片 ({images} {slides});;图片 ({images});;{SLIDE_FILTER}",
        )
        if not path:
            return
        file = Path(path).resolve()
        if not file.is_file():
            self.toast.emit("文件不存在，请重新选择")
        elif file.suffix.lower() in SLIDE_EXTENSIONS:
            self.slide_importer.start(str(file))
        elif file.suffix.lower() in IMAGE_EXTENSIONS:
            self._save_standby_image(str(file), str(file))
        else:
            self.toast.emit("请选择图片或 PPT 文件")

    def _save_standby_image(self, source: str, image_path: str):
        reader = QImageReader(image_path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            # 与素材库使用相同的 Pillow/HEIF 解码能力。
            try:
                from PIL import Image, ImageOps
                from PIL.ImageQt import ImageQt

                with Image.open(image_path) as original:
                    image = ImageQt(ImageOps.exif_transpose(original).convert("RGBA")).copy()
            except (OSError, ValueError):
                self.toast.emit("图片读取失败，请重新选择")
                return
        name = (
            "standby-b.png"
            if Path(self.document.show.standby).name == "standby.png"
            else ("standby.png")
        )
        target = self.directory / name
        if not image.save(str(target), "PNG"):
            self.toast.emit("未能保存待机画面，请重新选择")
            return
        self.document.show.standby = str(target)
        self.document.show.standby_source = source
        self._commit()

    @Slot(int)
    def selectScreen(self, index):
        screens = self._eligible_screens()
        if not 0 <= index < len(screens):
            return
        self._selected_screen = screens[index]
        if self.output_active:
            self._place_output()
        self.changed.emit()

    def bind_windows(self, control, output):
        self.control_window = control
        self.output_window = output
        self.output_guard = OutputGuard(output)
        control.screenChanged.connect(self._screens_changed)
        self._screens_changed()

    def _place_output(self):
        if not self.output_window or not self.outputReady:
            return False
        if self.output_guard:
            self.output_guard.stop()
            self.output_guard.prepare()
        screen = self._selected_screen
        self.output_window.setScreen(screen)
        self._output_screen = screen
        self.output_window.setGeometry(screen.geometry())
        self.output_window.showNormal()
        if self.output_guard:
            self.output_guard.start(screen)
        return True

    @Slot()
    def toggleOutputWindow(self):
        if self.output_active:
            self.outputClosed()
        elif self._place_output():
            self.output_active = True
            if not self.task_view_guard.start():
                self.toast.emit("无法启用 Win+Tab 保护，演出期间请勿打开任务视图")
            self.player.set_device_id(self._output_device_id)
            self.changed.emit()

    @Slot()
    def outputClosed(self):
        self.output_active = False
        self.task_view_guard.stop()
        if self.output_guard:
            self.output_guard.stop()
        if self.output_window:
            self.output_window.hide()
        self._output_screen = None
        self.player.set_device_id("")
        self.changed.emit()

    def _screen_removed(self, screen):
        if self._output_screen == screen:
            self.outputClosed()
            self.toast.emit("输出显示器已断开")
        if self._selected_screen == screen:
            self._selected_screen = None
        self.changed.emit()

    def _screen_added(self, screen):
        screen.geometryChanged.connect(self._screens_changed)
        self._screens_changed()

    def _screens_changed(self, *_):
        if self._selected_screen not in self._eligible_screens():
            self._selected_screen = None
            if self.output_active:
                self.outputClosed()
                self.toast.emit("输出屏幕与中控屏幕重合，已收回输出")
        elif self.output_active:
            self._place_output()
        self.changed.emit()

    @Slot(str, str, result=bool)
    def saveBot(self, app_id, secret):
        try:
            self.settings.set_secret("app_secret", secret.strip())
        except OSError:
            self.toast.emit("Windows 无法加密凭据，请检查当前用户账户")
            return False
        self.settings.data["app_id"] = app_id.strip()
        self.settings.save()
        self.changed.emit()
        return True

    @Slot()
    def toggleBot(self):
        if self.service.enabled and self.bot_state != "error":
            self.service.start(False)
        elif not self.settings.data.get("app_id") or not self._bot_secret():
            self.toast.emit("请先填写 AppID 和 AppSecret")
        else:
            self.service.start(True)

    def _bot_state(self, value):
        self.bot_state = value
        self.interactionChanged.emit()

    def _raffles(self, rows):
        self.raffles = rows
        self.interactionChanged.emit()

    def _event(self, event):
        kind, payload = event["type"], event["payload"]
        if kind == "danmaku.created" and self.comments_enabled:
            from .emoji import display_segments

            payload = {**payload, "segments": display_segments(payload)}
            self.danmaku.emit(payload)
        elif kind == "raffle.updated":
            self.raffle_stage = payload["stage"]
            self.interactionChanged.emit()
        elif kind == "poll.updated":
            self.poll_stage = payload["stage"]
            self.interactionChanged.emit()
        elif kind == "group.changed":
            self.group_link = payload
            self.interactionChanged.emit()
        elif kind == "stage.snapshot":
            self.group_link = payload.get("group", {})
            self.raffle_stage = payload["raffle"]
            self.poll_stage = payload.get("poll")
            self.interactionChanged.emit()
        elif kind == "raffle.error":
            self.toast.emit(payload["message"])

    @Slot()
    def toggleComments(self):
        self.comments_enabled = not self.comments_enabled
        self.interactionChanged.emit()

    @Slot(str, str, int, int)
    def createRaffle(self, title, keyword, count, duration):
        self.service.request(
            "POST",
            "raffles",
            {
                "title": title or "幸运抽奖",
                "keyword": keyword,
                "duration_seconds": duration,
                "show_keyword_danmaku": False,
                "prizes": [{"title": "幸运奖", "count": count}],
            },
            lambda _: self.service.refresh(),
        )

    @Slot(str, str)
    def raffleAction(self, raffle_id, action):
        self.service.request("POST", f"raffles/{raffle_id}/actions", {"action": action})

    def close(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        self.task_view_guard.stop()
        self._shutdown_phase("正在结束 PowerPoint 放映…")
        self.ppt.close()
        self._shutdown_phase("正在停止播放并释放资源…")
        if self.output_guard:
            self.output_guard.close()
        self.slide_importer.close()
        self.audio_match.close()
        self.catalog.close()
        self.raffle_desk.close()
        self.player.close()
        self.preview_player.close()
        self._shutdown_phase("正在关闭后台服务…")
        self.service.close()
        if self.output_window:
            self.output_window.hide()

    @Slot()
    def quit(self):
        if self._shutdown_state["busy"] or self._reset_state["busy"]:
            return
        self._shutdown_state = {"busy": True, "finished": False,
                                "phase": "正在准备关闭…", "progress": -1.0}
        self.shutdownChanged.emit()
        # Keep the control window visible and let the modal paint before teardown.
        QTimer.singleShot(150, self._finish_shutdown)

    def _shutdown_phase(self, phase):
        if self._shutdown_state["busy"]:
            self._shutdown_state["phase"] = phase
            self.shutdownChanged.emit()

    def _finish_shutdown(self):
        try:
            self.close()
        finally:
            self._shutdown_state["finished"] = True
            self.shutdownChanged.emit()
            QGuiApplication.quit()
