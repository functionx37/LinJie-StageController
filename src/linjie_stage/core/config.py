from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr


class StageConfig(BaseModel):
    stage_qq_enabled: bool = True
    stage_data_dir: Path = Path("data")
    stage_enabled_groups: set[str] = Field(default_factory=set)
    stage_allow_all_groups: bool = False
    stage_use_raffle_group_filter: bool = True
    stage_control_raffle_output: bool = False
    stage_api_token: SecretStr = SecretStr("")
    stage_display_token: SecretStr = SecretStr("")
    stage_message_interval_ms: int = Field(default=1000, ge=0, le=60000)
    stage_message_length_limit: int = Field(default=100, ge=1, le=2000)
    stage_danmaku_enabled: bool = True
    stage_moderation: Literal["off", "openai", "jev"] = "off"
    stage_moderation_url: str = ""
    stage_moderation_key: SecretStr = SecretStr("")
    stage_moderation_model: str = ""
    stage_moderation_timeout: float = Field(default=5, gt=0, le=30)
    stage_jev_block_threshold: float = Field(default=0.7, ge=0, le=1)
