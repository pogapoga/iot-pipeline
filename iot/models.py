import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Status = Literal["running", "idle", "fault", "off"]
Source = Literal["mqtt", "opcua", "rest"]
MACHINE_PATTERN = r"^[\w.\- ]{1,50}$"


def utcnow() -> datetime:
    """Naive UTC time: all timestamps in the database are UTC without time zone."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Reading(BaseModel):
    machine: str = Field(pattern=MACHINE_PATTERN)
    ts: datetime = Field(default_factory=utcnow)
    power_kw: float = Field(ge=0, le=100_000, allow_inf_nan=False)
    status: Status
    source: Source = "rest"

    @field_validator("ts")
    @classmethod
    def to_naive_utc(cls, v: datetime) -> datetime:
        return v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v


def machine_from_topic(topic: str) -> str | None:
    m = re.fullmatch(r"factory/([^/]+)/telemetry", topic)
    return m.group(1) if m else None
