"""节目编排的数据模型，不依赖界面或播放器。"""

from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def uid() -> str:
    return uuid4().hex[:12]


class Cue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=uid)
    path: str = ""
    name: str = ""
    # 图片由 GO 触发结束动作；音视频自然结束时执行 ppt/next，hold 停留，loop 循环。
    mode: Literal["ppt", "next", "hold", "loop"] = "ppt"
    volume: float = Field(default=1, ge=0, le=16, allow_inf_nan=False)
    # 兼容旧节目文件；淡入与图片定时功能已移除。
    fade: float = Field(default=0, ge=0, le=10)
    image_duration: float = Field(default=0, ge=0, le=86400)

    @property
    def title(self) -> str:
        return self.name or Path(self.path).stem or "未命名素材"


class MediaSource(BaseModel):
    id: str = Field(default_factory=uid)
    path: str
    files: list[str] = Field(default_factory=list)
    excluded: list[str] = Field(default_factory=list)

    @field_validator("files", "excluded")
    @classmethod
    def relative_files(cls, files):
        if any(Path(p).is_absolute() or ".." in Path(p).parts for p in files):
            raise ValueError("素材来源内的文件必须使用相对路径")
        return files


class PlaybackOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["ppt", "next", "hold", "loop"] | None = None
    volume: float | None = Field(default=None, ge=0, le=16, allow_inf_nan=False)
    fade: float | None = Field(default=None, ge=0, le=10)
    image_duration: float | None = Field(default=None, ge=0, le=86400)


class RundownEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=uid)
    asset_id: str
    overrides: PlaybackOverrides = Field(default_factory=PlaybackOverrides)


class Show(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[3] = 3
    name: str = "我的演出"
    assets: list[Cue] = Field(default_factory=list)
    order: list[RundownEntry] = Field(default_factory=list)
    library: list[str] = Field(default_factory=list)
    sources: list[MediaSource] = Field(default_factory=list)
    main_slides: str = ""
    standby: str = ""
    standby_source: str = ""
    standby_volume: float = Field(default=1, ge=0, le=16, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_order(self):
        ids = [c.id for c in self.assets]
        paths = [c.path for c in self.assets]
        if len(ids) != len(set(ids)) or len(paths) != len(set(paths)):
            raise ValueError("素材存在重复标识或路径")
        entry_ids = [entry.id for entry in self.order]
        if len(entry_ids) != len(set(entry_ids)) or set(entry_ids) & set(ids):
            raise ValueError("节目单条目标识必须唯一")
        if any(entry.asset_id not in ids for entry in self.order):
            raise ValueError("节目单引用了不存在的素材")
        return self

    def flat(self) -> list[Cue]:
        assets = {c.id: c for c in self.assets}
        return [
            assets[entry.asset_id].model_copy(update=entry.overrides.model_dump(exclude_none=True))
            for entry in self.order
        ]

    def find(self, cue_id: str) -> Cue | None:
        return next((c for c in self.assets if c.id == cue_id), None)

    def entry(self, entry_id: str) -> RundownEntry | None:
        return next((entry for entry in self.order if entry.id == entry_id), None)

    def resolve(self, entry_id: str) -> Cue | None:
        entry = self.entry(entry_id)
        cue = self.find(entry.asset_id) if entry else None
        return cue.model_copy(update=entry.overrides.model_dump(exclude_none=True)) if cue else None

    def asset(self, path: str) -> Cue:
        cue = next((c for c in self.assets if c.path == path), None)
        if cue is None:
            cue = Cue(path=path)
            self.assets.append(cue)
        return cue
