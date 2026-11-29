from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

Level = Literal["ERROR", "WARN", "INFO", "DEBUG", "VERBOSE"]


class LogEvent(BaseModel):
    event_id: UUID
    timestamp: datetime
    level: Level
    tag: str = Field(min_length=1, max_length=80)
    task_name: str | None = Field(default=None, max_length=80)
    message: str = Field(min_length=1, max_length=4096)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value


class LogBatch(BaseModel):
    device_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$", max_length=64)
    device_mode: str = Field(min_length=1, max_length=64)
    firmware_version: str | None = Field(default=None, max_length=64)
    logs: list[LogEvent] = Field(min_length=1)


class LoginRequest(BaseModel):
    username: str
    password: str


class DeviceCreate(BaseModel):
    device_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$", max_length=64)
    device_name: str = Field(min_length=1, max_length=120)
    device_mode: str = Field(min_length=1, max_length=64)
    firmware_version: str | None = Field(default=None, max_length=64)
    hardware_version: str | None = Field(default=None, max_length=64)


class DevicePatch(BaseModel):
    device_name: str | None = Field(default=None, min_length=1, max_length=120)
    device_mode: str | None = Field(default=None, min_length=1, max_length=64)
    firmware_version: str | None = Field(default=None, max_length=64)
    hardware_version: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
