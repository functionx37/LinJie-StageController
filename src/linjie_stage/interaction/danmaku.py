import asyncio
import logging
from collections import OrderedDict

from linjie_stage.core.config import StageConfig
from linjie_stage.core.events import EventHub
from linjie_stage.interaction.models import GroupMessage
from linjie_stage.interaction.moderation import Moderator
from linjie_stage.interaction.raffle import RaffleService
from linjie_stage.interaction.storage import Repository
from linjie_stage.interaction.voting import PollService

logger = logging.getLogger(__name__)


class MessageProcessor:
    def __init__(
        self,
        config: StageConfig,
        repository: Repository,
        raffles: RaffleService,
        events: EventHub,
        moderator: Moderator,
        polls: PollService | None = None,
    ):
        self.config, self.repo, self.raffles = config, repository, raffles
        self.events, self.moderator = events, moderator
        self.polls = polls
        self._last_message: OrderedDict[str, int] = OrderedDict()
        self._moderation_slots = asyncio.Semaphore(8)

    async def process(self, message: GroupMessage) -> bool:
        """返回是否发出了弹幕；报名登记与弹幕审核、限流相互独立。"""
        now = self.raffles.now()
        if message.is_bot or not self.repo.permits(message.bot_id, message.group_id, now):
            return False
        if not self.repo.claim_message(message.dedup_key, now):
            return False
        if self.polls and self.polls.handle_message(message):
            return False
        hide_keyword = self.raffles.handle_message(
            message, use_group_filter=self.config.stage_use_raffle_group_filter
        )
        if hide_keyword or not self.config.stage_danmaku_enabled:
            return False
        if not message.display_text.strip():
            return False
        if len(message.display_text) > self.config.stage_message_length_limit:
            return False
        sender_key = f"{message.bot_id}:{message.group_id}:{message.user_id}"
        last_time = self._last_message.get(sender_key)
        if last_time is not None and now - last_time < self.config.stage_message_interval_ms:
            return False
        self._last_message[sender_key] = now
        self._last_message.move_to_end(sender_key)
        if len(self._last_message) > 10000:
            self._last_message.popitem(last=False)
        try:
            async with self._moderation_slots:
                if not await self.moderator.allow(message.display_text):
                    return False
        except Exception as error:
            logger.warning("弹幕审核失败，本条未上屏：%s", type(error).__name__)
            return False
        if not self.repo.permits(message.bot_id, message.group_id, self.raffles.now()):
            return False
        self.events.publish(
            "danmaku.created",
            {
                "id": message.dedup_key,
                "group_id": message.group_id,
                "sender": {"id": message.participant_id, "name": message.name},
                "text": message.display_text,
                "segments": message.segments,
                "color": message.color,
            },
        )
        return True
