"""投票设置和生命周期；选项序号由顺序生成，不承载答题或抽奖语义。"""

from typing import Literal, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator

from .models import Model, new_id


class PollSettings(Model):
    title: str = Field(default="现场投票", min_length=1, max_length=60)
    numbering: Literal["number", "letter"] = "letter"
    options: list[str] = Field(min_length=2, max_length=26)
    multiple: bool = False
    max_choices: int = Field(default=1, ge=1, le=26)
    change_mode: Literal["append", "replace", "ignore"] = "append"
    show_vote_danmaku: bool = True
    # Read legacy saved settings without restoring the removed countdown feature.
    duration_seconds: int = Field(default=0, ge=0, le=86400)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("请填写投票标题")
        return value.strip()

    @field_validator("options")
    @classmethod
    def option_text(cls, values: list[str]) -> list[str]:
        result = [s.strip() for s in values]
        if any(not s or len(s) > 80 for s in result):
            raise ValueError("选项内容不能为空，且不能超过 80 字")
        return result

    @model_validator(mode="after")
    def limits(self, info: ValidationInfo) -> Self:
        self.duration_seconds = 0
        legacy = bool(info.context and info.context.get("legacy_poll"))
        if self.numbering == "number" and len(self.options) > 9 and not (
            legacy and len(self.options) == 10
        ):
            raise ValueError("数字序号最多 9 个选项")
        if not self.multiple:
            self.max_choices = 1
        if self.max_choices > len(self.options):
            raise ValueError("多选上限不能超过选项数")
        return self

    @property
    def codes(self) -> list[str]:
        return [str(i + 1) if self.numbering == "number" else chr(65 + i)
                for i in range(len(self.options))]


class Poll(Model):
    id: str = Field(default_factory=new_id)
    settings: PollSettings
    created_at: int
    phase: Literal["pending", "open", "closed"] = "pending"
    opened_at: int | None = None
    closes_at: int | None = None
    closed_at: int | None = None
    bot_id: str = ""
    group_id: str = ""
    numbering_version: int = Field(default=1, ge=1, le=2)


class PollAction(Model):
    action: Literal["start", "close", "resume", "reset", "screen", "duplicate"]
    visible: bool = True
