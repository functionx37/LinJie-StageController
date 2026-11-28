"""抽奖管理界面适配；完整开奖结果只供管理员界面使用。"""

import json
import re
import time
from datetime import datetime

from PySide6.QtCore import Property, QIODevice, QObject, QSaveFile, QTimer, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from linjie_stage.interaction.models import RaffleAction, RaffleSettings


class RaffleDesk(QObject):
    changed = Signal()
    saved = Signal()

    def __init__(self, service, toast):
        super().__init__()
        self.service = service
        self.toast = toast
        self.records = []
        self.selected_id = ""
        self.people = []
        self.saving = False
        self.loading_people = False
        self.deleting = set()
        self.clearing = False
        self.redrawing = set()
        self.redraw_timer = QTimer(self)
        self.redraw_timer.setSingleShot(True)
        self.redraw_timer.timeout.connect(self.refresh)
        service.rafflesChanged.connect(self._updated)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def _updated(self, records):
        if records == self.records:
            return
        self.records = records
        if self.selected_id not in {r["id"] for r in records}:
            self.selected_id = records[0]["id"] if records else ""
            self.people = []
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {
            "records": self.records,
            "selectedId": self.selected_id,
            "selected": next((r for r in self.records if r["id"] == self.selected_id), None),
            "entrants": self.people,
            "saving": self.saving,
            "clearing": self.clearing,
            "redrawing": list(self.redrawing),
        }

    @Slot(str)
    def select(self, raffle_id):
        self.selected_id = raffle_id
        self.people = []
        self.changed.emit()
        self.refresh()

    @Slot()
    def refresh(self):
        if not self.service.ready or self.service.closing:
            return
        self.service.refresh()
        if (
            self.selected_id
            and not self.clearing
            and self.selected_id not in self.deleting
            and not self.loading_people
        ):
            self.loading_people = True
            selected = self.selected_id

            def current():
                return (
                    selected == self.selected_id
                    and selected not in self.deleting
                    and not self.clearing
                )

            def people(result):
                if current() and result != self.people:
                    self.people = result
                    self.changed.emit()

            self.service.request(
                "GET",
                f"raffles/{selected}/entrants",
                callback=people,
                finished=lambda _: setattr(self, "loading_people", False),
                report_error=current,
            )

    @Slot(str, "QVariantMap")
    def save(self, raffle_id, values):
        if self.saving:
            return
        try:
            settings = RaffleSettings.model_validate(values)
        except ValueError:
            self.toast.emit("请检查奖项名称、抽奖口令和报名时间")
            return
        self.saving = True
        self.changed.emit()

        def saved(record):
            self.selected_id = record["id"]
            self.service.refresh()
            self.saved.emit()
            self.toast.emit("抽奖已保存")

        def finished(_):
            self.saving = False
            self.changed.emit()

        self.service.request(
            "PUT" if raffle_id else "POST",
            f"raffles/{raffle_id}" if raffle_id else "raffles",
            settings.model_dump(mode="json"),
            saved,
            finished,
        )

    @Slot(str, str, "QVariantMap")
    def action(self, raffle_id, action, extra):
        if action == "redraw" and raffle_id in self.redrawing:
            return
        try:
            command = RaffleAction.model_validate({**extra, "action": action})
        except ValueError:
            self.toast.emit("操作参数无效")
            return

        if action == "redraw":
            self.redrawing.add(raffle_id)
            self.changed.emit()

        def completed(record):
            self.selected_id = record["id"]
            self._updated([record if r["id"] == record["id"] else r for r in self.records])
            until = record.get("redraw_until")
            if until:
                self.redraw_timer.start(max(1, until - int(time.time() * 1000) + 50))
            self.refresh()

        def finished(_):
            self.redrawing.discard(raffle_id)
            self.changed.emit()

        self.service.request(
            "POST",
            f"raffles/{raffle_id}/actions",
            command.model_dump(mode="json"),
            completed,
            finished,
        )

    @Slot(str)
    def delete(self, raffle_id):
        if self.clearing or raffle_id in self.deleting:
            return
        self.deleting.add(raffle_id)

        def deleted(_):
            self._updated([record for record in self.records if record["id"] != raffle_id])
            self.refresh()

        self.service.request(
            "DELETE",
            f"raffles/{raffle_id}",
            callback=deleted,
            finished=lambda _: self.deleting.discard(raffle_id),
        )

    @Slot()
    def clear(self):
        if self.clearing:
            return
        self.clearing = True
        self.changed.emit()

        def cleared(_):
            self._updated([])
            self.toast.emit("抽奖列表已清空")
            self.service.refresh()

        def finished(_):
            self.clearing = False
            self.changed.emit()

        self.service.request("DELETE", "raffles", callback=cleared, finished=finished)

    @Slot()
    def exportResults(self):
        record = self.state["selected"]
        if not record or record["phase"] != "done":
            return

        settings = record["settings"]
        title = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", settings["title"]).rstrip(" .")
        dialog = QFileDialog(None, "导出名单")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("JSON 文件 (*.json)")
        dialog.setDefaultSuffix("json")
        dialog.selectFile(f"{title or '抽奖'} - 中奖名单.json")
        if not dialog.exec():
            return

        completed_at = record.get("completed_at")
        if completed_at is None:
            # Older records tracked individual reveals and the draw time.
            completed_at = max(record["revealed_at"].values(), default=record.get("drawn_at"))
        completed = (
            datetime.fromtimestamp(completed_at / 1000).astimezone().isoformat(timespec="seconds")
            if completed_at is not None
            else None
        )
        prizes = []
        for prize in settings["prizes"]:
            winners = record["results"].get(prize["id"], [])
            entry = {
                "title": prize["title"],
                "winners": [{"nickname": w["name"], "openid": w["user_id"]} for w in winners],
            }
            if prize["item"]:
                entry["item"] = prize["item"]
            prizes.append(entry)
        results = {"title": settings["title"], "completed_at": completed, "prizes": prizes}
        data = (json.dumps(results, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        file = QSaveFile(dialog.selectedFiles()[0])
        if (
            not file.open(QIODevice.OpenModeFlag.WriteOnly)
            or file.write(data) != len(data)
            or not file.commit()
        ):
            self.toast.emit("导出失败，请检查保存位置")
            return
        self.toast.emit("中奖名单已导出")

    def close(self):
        self.redraw_timer.stop()
        self.timer.stop()
