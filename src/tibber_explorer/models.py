"""Data models for Tibber Data API responses."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Home(BaseModel):
    """Represents a Tibber home."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class DeviceInfo(BaseModel):
    """Device information (name, brand, model)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    brand: str
    model: str


class SupportedHistory(BaseModel):
    """Supported history resolutions for a device."""

    model_config = ConfigDict(extra="forbid")

    resolutions: list[str]


class Device(BaseModel):
    """Represents a connected IoT device."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    external_id: str | None = Field(None, alias="externalId")
    info: DeviceInfo
    supported_history: SupportedHistory | None = Field(None, alias="supportedHistory")
    status: Any | None = None
    attributes: list[Any] | None = None  # DeviceAttribute - TODO: define model
    capabilities: list[Any] | None = None  # Capability - TODO: define model

    @property
    def name(self) -> str:
        """Convenience property to access device name."""
        return self.info.name

    @property
    def brand(self) -> str:
        """Convenience property to access device brand."""
        return self.info.brand

    @property
    def model(self) -> str:
        """Convenience property to access device model."""
        return self.info.model


class DeviceAttribute(BaseModel):
    """Represents a device attribute (e.g., firmware version, connectivity status)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    value: Any
    description: str | None = None
    available_values: list[str] | None = Field(None, alias="availableValues")


class Capability(BaseModel):
    """Represents a device capability with current value and unit."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    value: Any | None = None
    options: list[str] | None = None
    description: str | None = None
    unit: str | None = None
    available_values: list[str] | None = Field(None, alias="availableValues")


class HistoricalDataPoint(BaseModel):
    """Represents a single historical measurement point."""

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime
    values: dict[str, Any]


class PageInfo(BaseModel):
    """Cursor-based pagination information."""

    model_config = ConfigDict(extra="forbid")

    has_next_page: bool
    has_previous_page: bool
    start_cursor: str | None
    end_cursor: str | None


class HistoryResponse(BaseModel):
    """Response containing historical data with pagination."""

    model_config = ConfigDict(extra="forbid")

    data: list[HistoricalDataPoint]
    page_info: PageInfo
