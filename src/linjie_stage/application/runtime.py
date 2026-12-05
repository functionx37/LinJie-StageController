import asyncio
import logging
from contextlib import suppress

import httpx

from linjie_stage.core.config import StageConfig
from linjie_stage.core.events import EventHub
from linjie_stage.interaction.danmaku import MessageProcessor
from linjie_stage.interaction.moderation import PassModerator, RemoteModerator
from linjie_stage.interaction.raffle import RaffleError, RaffleService
from linjie_stage.interaction.storage import Repository
from linjie_stage.interaction.voting import PollError, PollService

logger = logging.getLogger(__name__)


class StageRuntime:
    def __init__(self, config: StageConfig):
        self.config = config
        self.events = EventHub()
        self.client = httpx.AsyncClient()
        moderator = (
            PassModerator()
            if config.stage_moderation == "off"
            else RemoteModerator(config, self.client)
        )
        self.repo = Repository(config.stage_data_dir / "stage.sqlite3")
        self.bot_state = "stopped"
        self.bot_id = ""
        self.raffles = RaffleService(
            self.repo,
            self.events,
            controlled_output=config.stage_control_raffle_output,
            check_start=self._check_raffle_start if config.stage_control_raffle_output else None,
            check_output=self._check_raffle_output,
        )
        self.polls = PollService(self.repo, self.events, check_start=self._poll_group,
                                 check_screen=self._check_poll_output)
        self.processor = MessageProcessor(
            config, self.repo, self.raffles, self.events, moderator, self.polls)
        self._ticker: asyncio.Task | None = None
        self.last_group = self.repo.active_group(self.raffles.now())

    def snapshot(self) -> dict:
        return self.events.envelope(
            "stage.snapshot",
            {
                "raffle": self.raffles.stage(),
                "poll": self.polls.stage(),
                "bot_state": self.bot_state,
                "group": self.repo.active_group(self.raffles.now()),
            },
        )

    def publish_group(self):
        group = self.repo.active_group(self.raffles.now())
        if group != self.last_group:
            self.last_group = group
            self.events.publish("group.changed", group)

    def set_bot_state(self, state: str, bot_id: str = "") -> None:
        self.bot_state = state
        self.bot_id = bot_id if state == "connected" else ""
        self.events.publish("bot.state", {"state": state})

    def _check_raffle_start(self, now: int) -> None:
        self._check_raffle_output()
        if self.bot_state != "connected" or not self.bot_id:
            raise RaffleError("QQ 机器人未连接，请先在 QQ 页连接")
        group = self.repo.active_group(now)
        if not group.get("group") or group.get("bot") != self.bot_id:
            raise RaffleError("QQ 活动群未连接，请让群主或管理员发送 /启用弹幕")

    def _check_raffle_output(self):
        if self.repo.poll_screen() or any(p.phase == "open" for p in self.repo.polls()):
            raise RaffleError("请先结束并撤下投票，再上屏抽奖")

    def _check_poll_output(self):
        if self.repo.on_screen() or any(
            r.phase in {"open", "closed", "revealing"} for r in self.repo.all()
        ):
            raise PollError("请先结束并撤下抽奖，再上屏投票")

    def _poll_group(self, now: int) -> dict:
        if self.bot_state != "connected" or not self.bot_id:
            raise PollError("QQ 机器人未连接，请先在 QQ 页连接")
        group = self.repo.active_group(now)
        if not group.get("group") or group.get("bot") != self.bot_id:
            raise PollError("QQ 活动群未连接，请让群主或管理员发送 /启用弹幕")
        return group

    async def start(self) -> None:
        self.raffles.recover()
        self.polls.recover()
        self._ticker = asyncio.create_task(self._run_ticker(), name="stage-raffle-ticker")

    async def _run_ticker(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            try:
                self.publish_group()
                self.raffles.tick()
            except Exception:
                logger.exception("互动调度执行失败")

    async def close(self) -> None:
        if self._ticker is not None:
            self._ticker.cancel()
            with suppress(asyncio.CancelledError):
                await self._ticker
        await self.client.aclose()
        self.repo.close()
