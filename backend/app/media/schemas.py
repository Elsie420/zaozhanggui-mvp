from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Copy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=40)
    selling_points: str = Field(default="", max_length=150)
    price_text: str = Field(default="", max_length=30)

    @field_validator("title", "selling_points", "price_text")
    @classmethod
    def clean_text(cls, value, info):
        if any(ord(c) < 32 and c not in "\n\t" for c in value):
            raise ValueError("文案包含不可打印字符")
        value = value.strip()
        if info.field_name == "title" and not value:
            raise ValueError("请输入标题")
        return value


class AssetRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    tag: Literal["dish", "making", "store", "person"]


class EditingPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["dish", "talking", "promo"] = "dish"
    duration_seconds: int = Field(default=20, ge=10, le=60)
    subtitle_style: Literal["bold", "clean", "serif"] = "bold"
    music_source: Literal["original", "reference", "none"] = "original"


class EditingOptions(EditingPreferences):
    reference_asset_id: UUID | None = None
    reference_audio_authorized: bool = False
    use_vision: bool = False
    use_asr: bool = False
    use_planner: bool = False
    remember_preferences: bool = False

    @model_validator(mode="after")
    def reference_audio(self):
        if self.music_source == "reference" and (not self.reference_asset_id or not self.reference_audio_authorized):
            raise ValueError("使用参考音轨需要上传参考视频并确认音频使用授权")
        return self


class EditSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    input_start: float = Field(default=0, ge=0, le=600, allow_inf_nan=False)
    duration: float = Field(ge=.4, le=60, allow_inf_nan=False)
    tag: Literal["dish", "making", "store", "person"] = "dish"
    label: str = Field(default="", max_length=60)


class EditSubtitle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: float = Field(ge=0, le=60, allow_inf_nan=False)
    end: float = Field(gt=0, le=60, allow_inf_nan=False)
    text: str = Field(max_length=120)

    @model_validator(mode="after")
    def valid_time(self):
        if self.end <= self.start or any(ord(c) < 32 and c not in "\n\t" for c in self.text):
            raise ValueError("字幕时间或内容无效")
        return self


class EditPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration_seconds: float = Field(ge=3, le=60, allow_inf_nan=False)
    segments: list[EditSegment] = Field(min_length=1, max_length=40)
    subtitles: list[EditSubtitle] = Field(default_factory=list, max_length=100)
    subtitle_style: Literal["bold", "clean", "serif"] = "bold"
    music_source: Literal["original", "reference", "none"] = "original"

    @model_validator(mode="after")
    def timeline(self):
        if abs(sum(s.duration for s in self.segments) - self.duration_seconds) > .11:
            raise ValueError("片段总时长与作品时长不一致")
        if any(s.end > self.duration_seconds + .05 for s in self.subtitles):
            raise ValueError("字幕超出作品时长")
        return self


class RenderWork(Copy):
    plan: EditPlan | None = None


class SavePreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    preferences: EditingPreferences
    notes: str = Field(default="", max_length=2000)


class CreateWork(Copy):
    kind: Literal["image", "video"]
    assets: list[AssetRef] = Field(default_factory=list, max_length=10)
    allow_ai: bool = True
    package_id: UUID | None = None
    editing: EditingOptions | None = None

    @model_validator(mode="after")
    def editing_kind(self):
        if self.editing and self.kind != "video":
            raise ValueError("参考剪辑只适用于视频作品")
        return self
