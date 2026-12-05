"""口令抽奖领域服务。时间统一使用 Unix 毫秒，不依赖 QQ、HTTP 或界面。"""

import secrets
import time
from collections.abc import Callable

from linjie_stage.core.events import EventHub
from linjie_stage.interaction.models import (
    Entrant,
    GroupMessage,
    Raffle,
    RaffleAction,
    RaffleSettings,
    normalize_keyword,
)
from linjie_stage.interaction.storage import Repository

# Reveal timings from danmaku-board/shared/raffle.ts.
REVEAL_INTRO_MS = 3200
REVEAL_HOLD_MS = 6000
REEL_MAX = 12
POOL_SIZE = 40
ACTIVE_PHASES = {"open", "closed", "revealing"}


def reveal_animation_ms(count: int) -> int:
    if count > REEL_MAX:
        return 900 + min(count, 60) * 45
    return 2600 + (count - 1) * 260


def redraw_animation_ms(count: int) -> int:
    # Cover the last reel landing and its bar/avatar transitions, or the last chip entry.
    if count > REEL_MAX:
        return 600 + (count - 1) * 45
    return 3000 + (count - 1) * 260


class RaffleError(ValueError):
    pass


class RaffleService:
    def __init__(
        self,
        repository: Repository,
        events: EventHub,
        now: Callable[[], int] | None = None,
        *,
        controlled_output: bool = False,
        check_start: Callable[[int], None] | None = None,
        check_output: Callable[[], None] | None = None,
    ):
        self.repo = repository
        self.events = events
        self.now = now or (lambda: int(time.time() * 1000))
        self.controlled_output = controlled_output
        self.check_start = check_start
        self.check_output = check_output
        self.random = secrets.SystemRandom()

    def get(self, raffle_id: str) -> Raffle:
        raffle = self.repo.get(raffle_id)
        if raffle is None:
            raise RaffleError("找不到这场抽奖")
        return raffle

    def list_raffles(self) -> list[dict]:
        raffles = self.repo.all()
        on_screen = self.repo.on_screen()
        return [self._detail(raffle, on_screen) for raffle in raffles]

    def detail(self, raffle_id: str) -> dict:
        raffle = self.get(raffle_id)
        return self._detail(raffle, self.repo.on_screen())

    @staticmethod
    def _winner_ids(raffles: list[Raffle]) -> set[str]:
        return {
            w.participant_id for r in raffles for winners in r.results.values() for w in winners
        }

    def _detail(self, raffle: Raffle, on_screen: str | None) -> dict:
        entrants = self.repo.entrants(raffle.id)
        return {
            **raffle.model_dump(mode="json"),
            "entrant_count": len(entrants),
            "on_screen": on_screen == raffle.id,
            "can_redraw": (
                raffle.phase == "done"
                and self.now() >= (raffle.redraw_until or 0)
                and bool(self._eligible(raffle))
            ),
            "manual_reveal_at": self._manual_reveal_at(raffle),
        }

    @staticmethod
    def _manual_reveal_at(raffle: Raffle) -> int | None:
        if (
            raffle.phase != "revealing"
            or raffle.settings.auto_reveal
            or not 0 < raffle.reveal_cursor < len(raffle.reveal_ids)
        ):
            return None
        previous_id = raffle.reveal_ids[raffle.reveal_cursor - 1]
        prize = next(p for p in raffle.settings.prizes if p.id == previous_id)
        return raffle.revealed_at[previous_id] + reveal_animation_ms(prize.count) + REVEAL_HOLD_MS

    def stage(self) -> dict | None:
        raffle_id = self.repo.on_screen()
        raffle = self.repo.get(raffle_id) if raffle_id else None
        if raffle is None:
            return None
        entrants = self.repo.entrants(raffle.id)
        return {
            "id": raffle.id,
            "title": raffle.settings.title,
            "keyword": raffle.settings.keyword,
            "phase": raffle.phase,
            "prizes": [p.model_dump() for p in raffle.settings.prizes],
            "start_at": raffle.settings.start_at,
            "opened_at": raffle.opened_at,
            "closes_at": raffle.closes_at,
            "entrant_count": len(entrants),
            "recent": [entrant.public() for entrant in entrants[-6:]],
            "reveal_order_ids": raffle.reveal_ids,
            "reveal_cursor": raffle.reveal_cursor,
            "revealed_at": raffle.revealed_at,
            "show_summary": raffle.show_summary,
            "pool": raffle.pool,
            "next_reveal_at": raffle.next_reveal_at,
            # 未揭晓奖项的结果绝不进入展示事件。
            "results": {
                prize_id: [winner.public() for winner in raffle.results.get(prize_id, [])]
                for prize_id in raffle.reveal_ids[: raffle.reveal_cursor]
            },
        }

    def _publish(self) -> None:
        self.events.publish("raffle.updated", {"stage": self.stage()})

    @staticmethod
    def _require(raffle: Raffle, *phases: str) -> None:
        if raffle.phase not in phases:
            raise RaffleError("当前抽奖状态不能执行这个操作")

    @staticmethod
    def _window(raffle: Raffle) -> tuple[int, int] | None:
        if raffle.phase == "open":
            return raffle.opened_at, raffle.closes_at
        settings = raffle.settings
        if raffle.phase == "pending" and settings.start_at is not None:
            end = (
                settings.end_at
                if settings.end_mode == "at"
                else (settings.start_at + settings.duration_seconds * 1000)
            )
            return settings.start_at, end
        return None

    def _check_schedule(
        self,
        settings: RaffleSettings,
        ignore_id: str | None = None,
        window: tuple[int, int] | None = None,
    ) -> None:
        start = settings.start_at if settings.start_at is not None else self.now()
        if settings.start_at is not None and settings.start_at < self.now():
            raise RaffleError("开始时间已经过了")
        if settings.end_mode == "at" and settings.end_at < start + 10000:
            raise RaffleError("截止时间至少要比开始时间晚 10 秒")
        if window is None and settings.start_at is not None:
            end = (
                settings.end_at
                if settings.end_mode == "at"
                else (start + settings.duration_seconds * 1000)
            )
            window = (start, end)
        if window is None:
            return
        for other in self.repo.all():
            other_window = self._window(other)
            if other.id != ignore_id and other_window:
                if window[0] < other_window[1] and window[1] > other_window[0]:
                    raise RaffleError(f"报名时间与「{other.settings.title}」重叠")

    def create(self, settings: RaffleSettings) -> Raffle:
        self._check_schedule(settings)
        raffle = Raffle(settings=settings, created_at=self.now())
        self.repo.save(raffle)
        self._publish()
        return raffle

    def update(self, raffle_id: str, settings: RaffleSettings) -> Raffle:
        raffle = self.get(raffle_id)
        self._require(raffle, "pending", "cancelled")
        self._check_schedule(settings, raffle_id)
        restart = raffle.phase == "cancelled"
        if restart:
            raffle = Raffle(id=raffle.id, created_at=raffle.created_at, settings=settings)
        else:
            raffle.settings = settings
        self.repo.save(raffle, reset_entrants=restart, hide_from_screen=restart)
        self._publish()
        return raffle

    def delete(self, raffle_id: str) -> None:
        self.get(raffle_id)
        self.repo.delete(raffle_id)
        self._publish()

    def clear(self) -> None:
        self.repo.clear_raffles()
        self._publish()

    def _require_on_screen(self, raffle: Raffle) -> None:
        if self.controlled_output and self.repo.on_screen() != raffle.id:
            raise RaffleError("请先将这场抽奖输出到屏幕")

    def _open(self, raffle: Raffle, now: int, end: int, *, manual: bool = False) -> None:
        if self.check_output is not None:
            self.check_output()
        if self.check_start is not None:
            self.check_start(now)
        if not manual:
            self._require_on_screen(raffle)
        occupied = ACTIVE_PHASES if self.controlled_output else {"open"}
        if any(r.phase in occupied and r.id != raffle.id for r in self.repo.all()):
            raise RaffleError("已有一场抽奖正在进行")
        if end <= now:
            raise RaffleError("报名截止时间已过")
        raffle.phase = "open"
        raffle.opened_at = now
        raffle.closes_at = end
        self.repo.save(raffle, show_on_screen=True)

    def _eligible(self, raffle: Raffle, excluded: set[str] | None = None) -> list[Entrant]:
        blocked = set(excluded or ())
        if raffle.settings.exclude_past_winners:
            for other in self.repo.all():
                if other.id != raffle.id:
                    blocked.update(w.participant_id for ws in other.results.values() for w in ws)
        return [e for e in self.repo.entrants(raffle.id) if e.participant_id not in blocked]

    def _draw(self, raffle: Raffle, now: int) -> None:
        candidates = self._eligible(raffle)
        self.random.shuffle(candidates)
        cursor = 0
        for prize in raffle.settings.prizes:
            raffle.results[prize.id] = candidates[cursor : cursor + prize.count]
            cursor += prize.count
        entrants = self.repo.entrants(raffle.id)
        raffle.pool = [
            entrant.name for entrant in self.random.sample(entrants, min(len(entrants), POOL_SIZE))
        ]
        raffle.phase = "revealing"
        raffle.drawn_at = now
        raffle.closes_at = min(raffle.closes_at or now, now)
        raffle.redrawn_out.clear()
        # The first prize always reveals automatically; later prizes may wait for the operator.
        raffle.next_reveal_at = now + REVEAL_INTRO_MS
        self.repo.set_screen(raffle.id)

    @staticmethod
    def _finish(raffle: Raffle, now: int, show_summary: bool) -> None:
        raffle.phase = "done"
        raffle.completed_at = now
        raffle.show_summary = show_summary
        raffle.next_reveal_at = None

    def _advance(self, raffle: Raffle, now: int) -> None:
        ids = raffle.reveal_ids
        if raffle.reveal_cursor == len(ids):
            self._finish(raffle, now, show_summary=len(ids) > 1)
            return

        prize_id = ids[raffle.reveal_cursor]
        raffle.reveal_cursor += 1
        raffle.revealed_at[prize_id] = now
        prize = next(prize for prize in raffle.settings.prizes if prize.id == prize_id)
        hold = REVEAL_HOLD_MS if len(ids) > 1 else 0
        raffle.next_reveal_at = (
            now + reveal_animation_ms(prize.count) + hold
            if raffle.settings.auto_reveal or raffle.reveal_cursor == len(ids)
            else None
        )

    def _redraw(self, raffle: Raffle, action: RaffleAction, now: int) -> None:
        if now < (raffle.redraw_until or 0):
            raise RaffleError("请等待重抽动画播放完成")
        prizes = raffle.settings.prizes
        target = next((p for p in prizes if p.id == action.prize_id), None)
        if action.prize_id and target is None:
            raise RaffleError("找不到这个奖项")
        if action.participant_id:
            winners = raffle.results.get(target.id, [])
            index = next(
                (i for i, w in enumerate(winners) if w.participant_id == action.participant_id),
                None,
            )
            if index is None:
                raise RaffleError("找不到这位中奖者")
            retained = {
                w.participant_id
                for prize_id, group in raffle.results.items()
                for i, w in enumerate(group)
                if prize_id != target.id or i != index
            }
            candidates = self._eligible(raffle, retained)
            if not candidates:
                raise RaffleError("没有符合条件的参与者")
            winners[index] = self.random.choice(candidates).model_copy(update={"redrawn_at": now})
        else:
            targets = [target] if target else prizes
            target_ids = {p.id for p in targets}
            retained = {
                w.participant_id
                for prize_id, group in raffle.results.items()
                if prize_id not in target_ids
                for w in group
            }
            candidates = self._eligible(raffle, retained)
            if not candidates:
                raise RaffleError("没有符合条件的参与者")
            self.random.shuffle(candidates)
            cursor = 0
            for prize in targets:
                raffle.results[prize.id] = [
                    w.model_copy(update={"redrawn_at": now})
                    for w in candidates[cursor : cursor + prize.count]
                ]
                cursor += prize.count
        raffle.redrawn_out.clear()
        affected = [target] if target else prizes
        raffle.redraw_until = now + max(redraw_animation_ms(p.count) for p in affected)

    def command(self, raffle_id: str, action: RaffleAction) -> Raffle:
        self.tick()
        raffle = self.get(raffle_id)
        now = self.now()
        match action.action:
            case "start":
                self._require(raffle, "pending")
                end = (
                    raffle.settings.end_at
                    if raffle.settings.end_mode == "at"
                    else (now + raffle.settings.duration_seconds * 1000)
                )
                # 手动提早开始也要重新检查与其他定时抽奖的冲突。
                settings = raffle.settings.model_copy(update={"start_at": None})
                self._check_schedule(settings, raffle.id, (now, end))
                self._open(raffle, now, end, manual=True)
                self._publish()
                return raffle
            case "close":
                self._require(raffle, "open")
                self._require_on_screen(raffle)
                raffle.phase, raffle.closes_at = "closed", now
            case "draw":
                self._require(raffle, "open", "closed")
                self._require_on_screen(raffle)
                self._draw(raffle, now)
            case "next":
                self._require(raffle, "revealing")
                self._require_on_screen(raffle)
                ready_at = self._manual_reveal_at(raffle)
                if ready_at is None or now < ready_at:
                    raise RaffleError("请等待当前奖项揭晓完成")
                self._advance(raffle, now)
            case "reveal_all":
                self._require(raffle, "revealing")
                if self.controlled_output:
                    raise RaffleError("开奖后会自动揭晓")
                ids = raffle.reveal_ids
                for prize_id in ids[raffle.reveal_cursor :]:
                    raffle.revealed_at[prize_id] = now
                raffle.reveal_cursor = len(ids)
                self._finish(raffle, now, show_summary=len(ids) > 1)
            case "extend":
                self._require(raffle, "open")
                self._require_on_screen(raffle)
                end = max(now + 5000, raffle.closes_at + action.seconds * 1000)
                settings = raffle.settings.model_copy(
                    update={"start_at": None, "end_mode": "duration"}
                )
                self._check_schedule(settings, raffle.id, (now, end))
                raffle.closes_at = end
            case "cancel":
                self._require(raffle, "pending", *ACTIVE_PHASES)
                raffle.phase = "cancelled"
                raffle.next_reveal_at = None
                raffle.results.clear()
            case "screen":
                if action.visible:
                    if self.check_output is not None:
                        self.check_output()
                    if self.controlled_output:
                        self._require(raffle, "pending", "open", "closed", "revealing", "done")
                        current = self.repo.on_screen()
                        if current and current != raffle.id:
                            raise RaffleError("请先撤下屏幕上的抽奖")
                        if raffle.phase not in ACTIVE_PHASES and any(
                            r.phase in ACTIVE_PHASES for r in self.repo.all()
                        ):
                            raise RaffleError("已有一场抽奖正在进行")
                    self.repo.set_screen(raffle.id)
                elif self.repo.on_screen() == raffle.id:
                    if self.controlled_output and raffle.phase in ACTIVE_PHASES:
                        raise RaffleError("抽奖进行中，结束或取消后才能撤下")
                    self.repo.set_screen(None)
            case "remove_entrant":
                self._require(raffle, "open", "closed")
                if not self.repo.ban(raffle.id, action.participant_id):
                    raise RaffleError("找不到这位参与者")
            case "redraw":
                phases = ("done",) if self.controlled_output else ("revealing", "done")
                self._require(raffle, *phases)
                self._redraw(raffle, action, now)
            case "duplicate":
                settings = raffle.settings.model_copy(
                    update={
                        "start_at": None,
                        "end_mode": "duration",
                        "end_at": None,
                    }
                )
                return self.create(settings)
        self.repo.save(raffle, hide_from_screen=action.action == "cancel")
        self._publish()
        return raffle

    def handle_message(self, message: GroupMessage, *, use_group_filter: bool = True) -> bool:
        """报名先于弹幕限流。返回值表示口令弹幕应该隐藏。"""
        self.tick()
        hide = False
        for raffle in self.repo.all():
            if raffle.phase != "open":
                continue
            settings = raffle.settings
            group_ids = settings.group_ids if use_group_filter else []
            if group_ids and message.group_id not in group_ids:
                continue
            text, keyword = normalize_keyword(message.text), normalize_keyword(settings.keyword)
            matches = text == keyword if settings.match_mode == "exact" else keyword in text
            if not matches:
                continue
            hide |= not settings.show_keyword_danmaku
            entrant = Entrant(
                participant_id=message.participant_id,
                bot_id=message.bot_id,
                user_id=message.user_id,
                group_id=message.group_id,
                name=message.name,
                avatar=message.avatar,
                joined_at=self.now(),
            )
            if self.repo.add_entrant(raffle.id, entrant):
                self._publish()
        return hide

    def tick(self) -> None:
        now = self.now()
        on_screen = self.repo.on_screen()
        for raffle in self.repo.all():
            changed = False
            can_advance = not self.controlled_output or on_screen == raffle.id
            if (
                raffle.phase == "pending"
                and raffle.settings.start_at is not None
                and now >= raffle.settings.start_at
            ):
                end = (
                    raffle.settings.end_at
                    if raffle.settings.end_mode == "at"
                    else (raffle.settings.start_at + raffle.settings.duration_seconds * 1000)
                )
                try:
                    self._open(raffle, now, end)
                except RaffleError as error:
                    raffle.settings.start_at = None
                    self.events.publish("raffle.error", {"id": raffle.id, "message": str(error)})
                changed = True
            if raffle.phase == "open" and now >= raffle.closes_at:
                raffle.phase = "closed"
                if raffle.settings.auto_draw and can_advance:
                    self._draw(raffle, now)
                changed = True
            if (
                raffle.phase == "revealing"
                and can_advance
                and raffle.next_reveal_at is not None
                and now >= raffle.next_reveal_at
            ):
                self._advance(raffle, now)
                changed = True
            if changed:
                self.repo.save(raffle)
                self._publish()

    def recover(self) -> None:
        """停机错过截止点时保持结果可控，重启不会突然自动开奖。"""
        now = self.now()
        on_screen = self.repo.on_screen()
        if self.controlled_output and on_screen:
            visible = self.repo.get(on_screen)
            if not visible or visible.phase == "cancelled":
                self.repo.set_screen(None)
        for raffle in self.repo.all():
            if raffle.phase == "open" and raffle.closes_at <= now:
                raffle.phase = "closed"
            elif (
                raffle.phase == "pending"
                and raffle.settings.start_at is not None
                and raffle.settings.start_at <= now
            ):
                end = (
                    raffle.settings.end_at
                    if raffle.settings.end_mode == "at"
                    else (raffle.settings.start_at + raffle.settings.duration_seconds * 1000)
                )
                if end > now:
                    try:
                        self._open(raffle, now, end)
                    except RaffleError:
                        raffle.settings.start_at = None
                else:
                    raffle.settings.start_at = None
            if raffle.phase == "revealing":
                should_resume = (
                    raffle.settings.auto_reveal
                    or raffle.reveal_cursor == 0
                    or raffle.reveal_cursor == len(raffle.reveal_ids)
                )
                raffle.next_reveal_at = now + REVEAL_INTRO_MS if should_resume else None
            if raffle.phase in ("revealing", "done") and not raffle.pool:
                entrants = self.repo.entrants(raffle.id)
                raffle.pool = [entrant.name for entrant in entrants[:POOL_SIZE]]
            self.repo.save(raffle)
