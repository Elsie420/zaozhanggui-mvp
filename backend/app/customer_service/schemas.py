from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


Platform = Literal["douyin", "meituan", "taobao-shangou"]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SettingsInput(StrictInput):
    name: str = Field(default="", max_length=80)
    hours: str = Field(default="", max_length=200)
    address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=80)
    extra: str = Field(default="", max_length=4000)


class MockMessageInput(StrictInput):
    platform: Platform
    account_id: str = Field(default="mock-store", min_length=1, max_length=128)
    customer_id: str = Field(min_length=1, max_length=128)
    customer_name: str = Field(min_length=1, max_length=80)
    event_id: str = Field(min_length=8, max_length=180)
    text: str = Field(min_length=1, max_length=4000)
    generate_reply: bool = True


class ConversationInput(StrictInput):
    memory: str | None = Field(default=None, max_length=2000)
    auto_reply: bool | None = None
    expected_revision: int = Field(ge=1)


class ReplyInput(StrictInput):
    request_id: str = Field(min_length=8, max_length=180)
    text: str = Field(min_length=1, max_length=4000)


class GenerateInput(StrictInput):
    pass
