from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Level = Literal["ERROR", "WARN", "INFO", "DEBUG", "VERBOSE"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LogEvent(StrictModel):
    event_id: UUID
    uptime_ms: int = Field(ge=0)
    timestamp: datetime | None = None
    level: Level
    tag: str = Field(min_length=1, max_length=80)
    task_name: str | None = Field(default=None, max_length=80)
    message: str = Field(min_length=1, max_length=4096)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def timezone_required(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamp must include a timezone")
        return value


class LogBatch(StrictModel):
    device_id: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$",
        max_length=64,
    )
    firmware_version: str | None = Field(default=None, max_length=64)
    logs: list[LogEvent] = Field(min_length=1)


class LoginRequest(StrictModel):
    username: str
    password: str


class DeviceCreate(StrictModel):
    device_id: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$",
        max_length=64,
    )
    device_name: str = Field(min_length=1, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=64)
    hardware_version: str | None = Field(default=None, max_length=64)


class DevicePatch(StrictModel):
    device_name: str | None = Field(default=None, min_length=1, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=64)
    hardware_version: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
