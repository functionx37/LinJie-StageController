"""投票页的 Qt 适配。投票记录和公开大屏状态来自互动子进程。"""

from PySide6.QtCore import Property, QObject, Signal, Slot

from linjie_stage.interaction.voting_models import PollAction, PollSettings


class PollDesk(QObject):
    changed = Signal()
    saved = Signal()

    def __init__(self, service, toast):
        super().__init__()
        self.service, self.toast = service, toast
        self.records = []
        self.selected_id = ""
        self.saving = self.busy = self.loading = False
        self.revision = 0
        service.event.connect(self._event)
        service.status.connect(lambda _: self.changed.emit())

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {"records": self.records, "selectedId": self.selected_id,
                "selected": next((r for r in self.records if r["id"] == self.selected_id), None),
                "saving": self.saving, "busy": self.busy, "ready": self.service.ready}

    def _event(self, event):
        if event["type"] == "stage.snapshot":
            self.refresh()
        elif event["type"] == "poll.updated":
            payload = event["payload"]
            self.revision += 1
            record = payload.get("poll")
            if payload.get("cleared"):
                self._updated([])
            elif record:
                self._upsert(record)
            else:
                self._updated([r for r in self.records if r["id"] != payload["deleted_id"]])

    def _upsert(self, record):
        records = [record if r["id"] == record["id"] else r for r in self.records]
        if not any(r["id"] == record["id"] for r in records):
            records.insert(0, record)
        self._updated(records)

    def _updated(self, records):
        self.records = records
        if not any(r["id"] == self.selected_id for r in records):
            self.selected_id = records[0]["id"] if records else ""
        self.changed.emit()

    @Slot()
    def refresh(self):
        if self.loading or not self.service.ready or self.service.closing:
            return
        self.loading = True
        revision = self.revision

        def updated(records):
            if revision == self.revision:
                self._updated(records)

        def finished(ok):
            self.loading = False
            if ok and revision != self.revision:
                self.refresh()

        self.service.request("GET", "polls", callback=updated, finished=finished)

    @Slot(str)
    def select(self, poll_id):
        self.selected_id = poll_id
        self.changed.emit()

    def _ready(self):
        if not self.service.ready:
            self.toast.emit("互动服务尚未就绪，请稍候")
            return False
        return not self.busy and not self.saving

    @Slot(str, "QVariantMap")
    def save(self, poll_id, values):
        if not self._ready():
            return
        try:
            settings = PollSettings.model_validate(values)
        except ValueError as error:
            self.toast.emit(str(error.errors()[0]["msg"]).removeprefix("Value error, "))
            return
        self.saving = True
        self.changed.emit()

        def saved(record):
            self.selected_id = record["id"]
            self._upsert(record)
            self.saved.emit()
            self.toast.emit("投票已保存")

        def finished(_):
            self.saving = False
            self.changed.emit()

        self.service.request("PUT" if poll_id else "POST",
                             f"polls/{poll_id}" if poll_id else "polls",
                             settings.model_dump(mode="json"), saved, finished)

    @Slot(str, str, "QVariantMap")
    def action(self, poll_id, action, values):
        if not self._ready():
            return
        try:
            command = PollAction.model_validate({**values, "action": action})
        except ValueError:
            self.toast.emit("投票操作参数无效")
            return
        self.busy = True
        self.changed.emit()
        revision = self.revision

        def completed(record):
            self.selected_id = record["id"]
            # HTTP and WebSocket delivery can interleave; never overwrite a newer vote event.
            if revision == self.revision or not any(r["id"] == record["id"] for r in self.records):
                self._upsert(record)
            else:
                self.changed.emit()

        def finished(_):
            self.busy = False
            self.changed.emit()

        self.service.request("POST", f"polls/{poll_id}/actions",
                             command.model_dump(mode="json"), completed, finished)

    @Slot(str)
    def delete(self, poll_id):
        if not self._ready():
            return
        self.busy = True
        self.changed.emit()

        def deleted(_):
            self._updated([r for r in self.records if r["id"] != poll_id])

        def finished(_):
            self.busy = False
            self.changed.emit()

        self.service.request("DELETE", f"polls/{poll_id}", callback=deleted, finished=finished)

    @Slot()
    def clear(self):
        if not self._ready():
            return
        self.busy = True
        self.changed.emit()

        def finished(_):
            self.busy = False
            self.changed.emit()

        self.service.request("DELETE", "polls", callback=lambda _: self._updated([]),
                             finished=finished)
