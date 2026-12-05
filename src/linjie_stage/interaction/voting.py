"""可配置投票：消息内匹配、去重，以及有序的多次选择处理。"""

import time
import unicodedata
from collections.abc import Callable

from linjie_stage.core.events import EventHub

from .models import GroupMessage
from .storage import Repository
from .voting_models import Poll, PollAction, PollSettings


class PollError(ValueError):
    pass


def parse_ballot(text: str, settings: PollSettings) -> list[str]:
    """匹配消息包含的序号或完整选项内容，按首次出现位置去重排列。"""
    text = unicodedata.normalize("NFKC", text).strip().upper()
    matches = []
    for index, (code, content) in enumerate(zip(settings.codes, settings.options, strict=True)):
        content = unicodedata.normalize("NFKC", content).strip().upper()
        positions = [p for p in (text.find(code), text.find(content)) if p >= 0]
        if positions:
            matches.append((min(positions), index, code))
    return [code for _, _, code in sorted(matches)]


class PollService:
    def __init__(self, repo: Repository, events: EventHub,
                 now: Callable[[], int] | None = None, *,
                 check_start: Callable[[int], dict] | None = None,
                 check_screen: Callable[[], None] | None = None):
        self.repo, self.events = repo, events
        self.now = now or (lambda: int(time.time() * 1000))
        self.check_start, self.check_screen = check_start, check_screen

    def get(self, poll_id: str) -> Poll:
        record = self.repo.poll(poll_id)
        if record is None:
            raise PollError("找不到这场投票")
        return record

    def detail(self, poll_id: str) -> dict:
        record = self.get(poll_id)
        counts, people = self.repo.poll_counts(poll_id)
        return {**record.model_dump(mode="json"),
                "on_screen": self.repo.poll_screen() == poll_id,
                "participants": people, "total_votes": sum(counts.values()),
                "options": [{"code": code, "text": text, "count": counts.get(code, 0)}
                            for code, text in zip(record.settings.codes, record.settings.options,
                                                  strict=True)]}

    def list_polls(self) -> list[dict]:
        return [self.detail(record.id) for record in self.repo.polls()]

    def stage(self) -> dict | None:
        poll_id = self.repo.poll_screen()
        if not poll_id or self.repo.poll(poll_id) is None:
            return None
        detail = self.detail(poll_id)
        return {key: detail[key] for key in ("id", "settings", "phase", "opened_at", "closes_at",
                                             "options", "participants", "total_votes")}

    def _publish(self, poll_id: str, *, deleted: bool = False):
        self.events.publish("poll.updated", {
            "poll": None if deleted else self.detail(poll_id),
            "deleted_id": poll_id if deleted else None, "stage": self.stage()})

    def create(self, settings: PollSettings) -> Poll:
        record = Poll(settings=settings, created_at=self.now(), numbering_version=2)
        self.repo.save_poll(record)
        self._publish(record.id)
        return record

    def update(self, poll_id: str, settings: PollSettings):
        record = self.get(poll_id)
        if record.phase != "pending":
            raise PollError("投票开始后不能修改规则；请复制为新投票")
        record.settings = settings
        self.repo.save_poll(record)
        self._publish(record.id)

    def delete(self, poll_id: str):
        self.get(poll_id)
        self.repo.delete_poll(poll_id)
        self._publish(poll_id, deleted=True)

    def clear(self):
        self.repo.clear_polls()
        self.events.publish("poll.updated", {
            "poll": None, "deleted_id": None, "cleared": True, "stage": None})

    def command(self, poll_id: str, action: PollAction) -> Poll:
        record = self.get(poll_id)
        now, screen, reset = self.now(), None, False
        match action.action:
            case "start" | "resume":
                expected = "pending" if action.action == "start" else "closed"
                if record.phase != expected:
                    raise PollError("当前状态不能开始投票")
                if any(p.phase == "open" and p.id != poll_id for p in self.repo.polls()):
                    raise PollError("已有一场投票正在进行")
                self._check_screen(poll_id)
                group = self.check_start(now) if self.check_start else {}
                if action.action == "resume" and record.group_id and (
                    record.bot_id != group.get("bot") or record.group_id != group.get("group")
                ):
                    raise PollError("活动群已改变，请切回原群或复制为新投票")
                record.bot_id, record.group_id = group.get("bot", ""), group.get("group", "")
                record.phase, record.closed_at = "open", None
                record.opened_at = now
                record.closes_at = None
                screen = True
            case "close":
                if record.phase != "open":
                    raise PollError("只有进行中的投票可以结束")
                record.phase, record.closed_at = "closed", now
            case "reset":
                if record.phase == "open":
                    raise PollError("请先结束投票再清零")
                record.phase = "pending"
                record.opened_at = record.closes_at = record.closed_at = None
                record.bot_id = record.group_id = ""
                reset = True
            case "screen":
                if action.visible:
                    self._check_screen(poll_id)
                screen = action.visible
            case "duplicate":
                return self.create(record.settings.model_copy(deep=True))
        self.repo.save_poll(record, reset=reset, screen=screen)
        self._publish(poll_id)
        return record

    def _check_screen(self, poll_id: str):
        if self.check_screen:
            self.check_screen()
        if any(p.phase == "open" and p.id != poll_id for p in self.repo.polls()):
            raise PollError("已有一场投票正在进行")
        current = self.repo.poll_screen()
        if current and current != poll_id:
            raise PollError("请先撤下屏幕上的投票")

    def handle_message(self, message: GroupMessage) -> bool:
        """先登记投票，返回投票消息是否应从弹幕中隐藏。"""
        record = next((p for p in self.repo.polls() if p.phase == "open"), None)
        if record is None or message.is_bot:
            return False
        if record.group_id and (message.bot_id, message.group_id) != (
            record.bot_id, record.group_id
        ):
            return False
        choices = parse_ballot(message.text, record.settings)
        if not choices:
            return False
        hide = not record.settings.show_vote_danmaku
        # Reject over-limit messages only after per-message option deduplication.
        if len(choices) > record.settings.max_choices:
            return hide
        previous = self.repo.ordered_ballot(record.id, message.participant_id)
        mode = record.settings.change_mode
        if mode == "ignore" and previous:
            return hide
        if mode == "append":
            choices = [code for code in previous if code not in choices] + choices
            choices = choices[-record.settings.max_choices:]
        if choices != previous:
            self.repo.set_ballot(record.id, message.participant_id, choices)
            if set(choices) != set(previous):
                self._publish(record.id)
        return hide

    def recover(self):
        # Existing saved countdowns no longer end a manually controlled poll.
        for record in self.repo.polls():
            changed = record.closes_at is not None
            record.closes_at = None
            if record.settings.numbering == "number" and len(record.settings.options) == 10:
                # Preserve all ten existing options without retaining a numeric zero option.
                old = "0123456789" if record.numbering_version == 1 else "1234567890"
                record.settings.numbering = "letter"
                mapping = dict(zip(old, record.settings.codes, strict=True))
                self.repo.migrate_poll_numbering(record, mapping)
            elif record.numbering_version == 1:
                self.repo.migrate_poll_numbering(record)
            elif changed:
                self.repo.save_poll(record)
