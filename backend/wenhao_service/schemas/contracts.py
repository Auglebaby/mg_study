import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..models import CST

Channel = Literal["system", "wechat", "wecom", "sms", "email"]
Kind = Literal[
    "leave_approval",
    "complaint_follow",
    "confirmation",
    "psych_alert",
    "report_remind",
    "custom",
    "reception",
]
Code = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,63}$")]
Clock = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Title = Annotated[str, StringConstraints(min_length=1, max_length=255)]
Content = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
DEFAULT_TARGET_URL = "/api/wenhao/web/"
H5_TARGET = re.compile(
    r"/wechat_app/h5/\?view=(?:leave|feedback|scores)&id=[1-9]\d{0,19}"
)
QIMEI_TARGET = re.compile(
    r"/qimei/\?view=(?:academic|chat|guardian|ops|progress|risk|workspace)"
    r"(?:&handover_id=[1-9]\d{0,19})?"
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Target(Input):
    related_type: Code | None = None
    related_id: PositiveInt | None = None
    target_url: str = Field(default=DEFAULT_TARGET_URL, max_length=512)

    @field_validator("target_url", mode="before")
    @classmethod
    def blank_default(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return DEFAULT_TARGET_URL
        return v

    @field_validator("target_url")
    @classmethod
    def local_only(cls, v):
        v = v.strip()
        if (
            not v.startswith("/")
            or v.startswith("//")
            or "//" in v
            or "\\" in v
            or not re.fullmatch(r"[\x21-\x7e]+", v)
        ):
            raise ValueError("请使用站内相对路径")
        if re.fullmatch(r"/[a-zA-Z0-9_/-]*(?:#[a-zA-Z0-9_/-]+)?", v):
            return v
        if H5_TARGET.fullmatch(v) or QIMEI_TARGET.fullmatch(v):
            return v
        raise ValueError("请使用站内相对路径或已登记的站内 H5 路由")


class Notice(Target):
    user_id: PositiveInt
    notification_type: Code
    title: Title | None = None
    content: Content | None = None
    channels: list[Channel] = Field(default=["system"], min_length=1, max_length=5)
    idempotency_key: str | None = Field(None, min_length=1, max_length=128)
    template_code: Code | None = None
    variables: dict[Code, str | int] = {}
    priority: Literal["normal", "high", "urgent"] = "normal"

    @model_validator(mode="before")
    @classmethod
    def single_channel(cls, data):
        if isinstance(data, dict) and "channel" in data and "channels" not in data:
            data = data.copy()
            data["channels"] = [data.pop("channel")]
        return data

    @model_validator(mode="after")
    def valid_message(self):
        if not self.template_code and not (self.title and self.content):
            raise ValueError("需要标题和内容或模板")
        if self.priority == "urgent" and self.notification_type != "psych_alert":
            raise ValueError("紧急通道限心理预警")
        return self


class Broadcast(Input):
    audience: str = Field(
        default="", pattern=r"^(?:(role|department|group)/[a-zA-Z0-9_-]{1,64})?$"
    )
    user_ids: list[PositiveInt] = Field(default=[], max_length=100)
    title: Title
    content: Content
    notification_type: Code
    channels: list[Channel] = Field(default=["system"], min_length=1, max_length=5)
    idempotency_key: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_target(self):
        if bool(self.user_ids) == bool(self.audience):
            raise ValueError("选择一组用户或一个已登记的接收范围")
        return self


class NewTodo(Target):
    assignee_id: PositiveInt
    todo_type: Kind
    related_type: Code
    related_id: PositiveInt
    title: Title
    description: str = Field("", max_length=4000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    due_time: datetime | None = None

    @field_validator("due_time")
    @classmethod
    def local_time(cls, v):
        return v.astimezone(CST).replace(tzinfo=None) if v and v.tzinfo else v


class Change(Input):
    preview_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    status: Literal["pending", "in_progress", "done", "cancelled"]
    assignee_id: PositiveInt | None = None
    confirmed: bool = False


class Quiet(Input):
    quiet_start: Clock = "22:00"
    quiet_end: Clock = "08:00"


class Rule(Quiet):
    todo_type: Kind
    enabled: bool = True
    mode: Literal["interval", "daily", "deadline"]
    at: Clock = "09:00"
    interval_minutes: int = Field(120, ge=1, le=43200)
    first_minutes: int = Field(30, ge=0, le=43200)
    before_minutes: int = Field(60, ge=-43200, le=43200)
    daily_limit: int = Field(3, ge=1, le=50)
    weekdays_only: bool = False
    include_in_progress: bool = True
    channels: list[Channel] = Field(default=["system"], min_length=1, max_length=5)


class Policy(Quiet):
    hourly_limit: int = Field(10, ge=1, le=500)


class Template(Input):
    code: Code
    title: Title
    content: Content


class Run(Input):
    dry_run: bool = True
    todo_type: Kind | None = None
