"""Strict Pydantic v2 schemas for IoT devices."""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DeviceStatus = Literal["active", "inactive", "maintenance"]
MAX_METADATA_BYTES = 32 * 1024


def validate_metadata_size(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Reject metadata that exceeds the bounded serialized JSON size."""

    if metadata is None:
        return None
    serialized = json.dumps(
        metadata,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(serialized) > MAX_METADATA_BYTES:
        raise ValueError("metadata cannot exceed 32 KiB when serialized")
    return metadata


class DeviceBase(BaseModel):
    """Fields shared by stored and public device representations."""

    name: str = Field(min_length=1, max_length=120)
    type: str = Field(min_length=1, max_length=80)
    location: str = Field(min_length=1, max_length=200)
    status: DeviceStatus
    metadata: dict[str, Any] | None = None

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DeviceCreate(DeviceBase):
    """Payload required to create or fully replace a device."""

    _validate_metadata_size = field_validator("metadata")(validate_metadata_size)


class DeviceUpdate(BaseModel):
    """Payload for partial updates; omitted fields remain unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    type: str | None = Field(default=None, min_length=1, max_length=80)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    status: DeviceStatus | None = None
    metadata: dict[str, Any] | None = None

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    _validate_metadata_size = field_validator("metadata")(validate_metadata_size)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "DeviceUpdate":
        """Allow omission but reject explicit null for required device fields."""

        required_fields = {"name", "type", "location", "status"}
        for field_name in required_fields & self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class DeviceInDB(DeviceBase):
    """Canonical device representation stored in MongoDB."""

    id: str
    created_at: datetime
    updated_at: datetime


class DeviceResponse(DeviceInDB):
    """Public API response for a device."""


class DeviceStats(BaseModel):
    """Aggregated device totals by status."""

    active: int = Field(default=0, ge=0)
    inactive: int = Field(default=0, ge=0)
    maintenance: int = Field(default=0, ge=0)
    total: int = Field(default=0, ge=0)
