import hashlib
import unicodedata
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def new_id() -> str:
    return uuid4().hex


def normalize_keyword(text: str) -> str:
    text = "".join(
        ch
        for ch in unicodedata.normalize("NFKC", text).casefold()
        if not ch.isspace() and unicodedata.category(ch) != "Cf"
    )
    while text and unicodedata.category(text[0])[0] in "PS":
        text = text[1:]
    while text and unicodedata.category(text[-1])[0] in "PS":
        text = text[:-1]
    return text


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GroupMessage(Model):
    bot_id: str
    group_id: str
    user_id: str
    message_id: str
    name: str
    avatar: str = ""
    text: str
    segments: list[dict] = Field(default_factory=list)
    color: str | None = None
    is_bot: bool = False

    @property
    def display_text(self) -> str:
        if not self.segments:
            return self.text
        return "".join(
            s["text"] if s["type"] == "text" else f"[QQ表情{s['id']}]" for s in self.segments
        ).strip()

    @property
    def participant_id(self) -> str:
        return hashlib.sha256(f"{self.bot_id}:{self.user_id}".encode()).hexdigest()[:24]

    @property
    def dedup_key(self) -> str:
        return f"{self.bot_id}:{self.group_id}:{self.message_id}"


class Prize(Model):
    id: str = Field(default_factory=new_id, pattern=r"^[\w-]{1,40}$")
    title: str = Field(min_length=1, max_length=20)
    item: str = Field(default="", max_length=40)
    count: int = Field(default=1, ge=1, le=200)


class RaffleSettings(Model):
    title: str = Field(default="幸运抽奖", min_length=1, max_length=30)
    keyword: str = Field(min_length=1, max_length=30)
    match_mode: Literal["exact", "contains"] = "exact"
    group_ids: list[str] = Field(default_factory=list, max_length=100)
    show_keyword_danmaku: bool = True
    start_at: int | None = Field(default=None, ge=0)
    end_mode: Literal["duration", "at"] = "duration"
    duration_seconds: int = Field(default=180, ge=10, le=86400)
    end_at: int | None = Field(default=None, ge=0)
    prizes: list[Prize] = Field(min_length=1, max_length=20)
    exclude_past_winners: bool = True
    auto_draw: bool = True
    auto_reveal: bool = False
    reveal_order: Literal["forward", "reverse"] = "reverse"
    # Accepted for existing saved settings. The original display determines the timing.
    reveal_interval_seconds: int = Field(default=9, ge=1, le=300)

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        if not normalize_keyword(self.keyword):
            raise ValueError("口令必须包含文字或数字")
        if len({p.id for p in self.prizes}) != len(self.prizes):
            raise ValueError("奖项 ID 不能重复")
        if self.end_mode == "at" and self.end_at is None:
            raise ValueError("需要设置截止时间 end_at")
        return self


class Entrant(Model):
    participant_id: str
    bot_id: str
    user_id: str
    group_id: str
    name: str
    avatar: str = ""
    joined_at: int
    redrawn_at: int | None = None

    def public(self) -> dict:
        return {
            "participant_id": self.participant_id,
            "name": self.name,
            "avatar": self.avatar,
            "tag": self.user_id[-4:].upper(),
            "redrawn_at": self.redrawn_at,
        }


class Raffle(Model):
    id: str = Field(default_factory=new_id)
    settings: RaffleSettings
    created_at: int
    phase: Literal["pending", "open", "closed", "revealing", "done", "cancelled"] = "pending"
    opened_at: int | None = None
    closes_at: int | None = None
    drawn_at: int | None = None
    completed_at: int | None = None
    results: dict[str, list[Entrant]] = Field(default_factory=dict)
    redrawn_out: list[str] = Field(default_factory=list)
    reveal_cursor: int = 0
    revealed_at: dict[str, int] = Field(default_factory=dict)
    show_summary: bool = False
    pool: list[str] = Field(default_factory=list)
    next_reveal_at: int | None = None
    redraw_until: int | None = None

    @model_validator(mode="after")
    def restore_summary(self) -> Self:
        # Finished multi-prize draws saved before this field existed show their results.
        if "show_summary" not in self.model_fields_set and self.phase == "done":
            self.show_summary = len(self.settings.prizes) > 1
        return self

    @property
    def reveal_ids(self) -> list[str]:
        ids = [prize.id for prize in self.settings.prizes]
        return ids[::-1] if self.settings.reveal_order == "reverse" else ids


class RaffleAction(Model):
    action: Literal[
        "start",
        "close",
        "draw",
        "next",
        "reveal_all",
        "cancel",
        "screen",
        "extend",
        "redraw",
        "remove_entrant",
        "duplicate",
    ]
    seconds: int = Field(default=0, ge=-3600, le=3600)
    visible: bool = True
    prize_id: str | None = None
    participant_id: str | None = None

    @model_validator(mode="after")
    def validate_action(self) -> Self:
        if self.action == "remove_entrant" and not self.participant_id:
            raise ValueError("需要 participant_id")
        if self.action == "redraw" and self.participant_id and not self.prize_id:
            raise ValueError("需要 prize_id")
        return self
