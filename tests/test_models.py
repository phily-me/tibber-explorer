"""Test data models for Tibber Data API responses."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from tibber_explorer.models import (
    Capability,
    Device,
    DeviceAttribute,
    HistoricalDataPoint,
    HistoryResponse,
    Home,
    PageInfo,
)


class TestHome:
    """Tests for Home model."""

    def test_home_model_with_minimal_fields(self):
        """Home model accepts minimal required fields."""
        home = Home(id="home-123", name="My Home")
        assert home.id == "home-123"
        assert home.name == "My Home"

    def test_home_model_rejects_extra_fields(self):
        """Home model rejects unexpected fields (fail-fast)."""
        with pytest.raises(ValidationError):
            Home(id="home-123", name="My Home", unexpected_field="value")


class TestDeviceAttribute:
    """Tests for DeviceAttribute model."""

    def test_device_attribute_with_string_value(self):
        """DeviceAttribute handles string values."""
        attr = DeviceAttribute(id="firmwareVersion", value="1.2.3")
        assert attr.id == "firmwareVersion"
        assert attr.value == "1.2.3"

    def test_device_attribute_with_numeric_value(self):
        """DeviceAttribute handles numeric values."""
        attr = DeviceAttribute(id="signalStrength", value=85)
        assert attr.value == 85


class TestCapability:
    """Tests for Capability model."""

    def test_capability_with_required_fields(self):
        """Capability model validates required fields."""
        cap = Capability(
            id="storage.stateOfCharge",
            value=85.5,
            options=["charging", "discharging", "idle"],
        )
        assert cap.id == "storage.stateOfCharge"
        assert cap.value == 85.5
        assert cap.options == ["charging", "discharging", "idle"]

    def test_capability_value_can_be_none(self):
        """Capability allows None as value."""
        cap = Capability(id="status", value=None)
        assert cap.value is None


class TestDevice:
    """Tests for Device model."""

    def test_device_with_minimal_fields(self):
        """Device model accepts minimal required fields."""
        from tibber_explorer.models import DeviceInfo

        device = Device(
            id="device-123",
            info=DeviceInfo(
                name="Smart Plug",
                brand="Tibber",
                model="TP-001",
            ),
        )
        assert device.id == "device-123"
        assert device.name == "Smart Plug"
        assert device.brand == "Tibber"
        assert device.model == "TP-001"

    def test_device_with_attributes_and_capabilities(self):
        """Device model handles real API structure with camelCase."""
        from tibber_explorer.models import DeviceInfo, SupportedHistory

        # Test with real API structure (camelCase)
        device = Device(
            id="device-123",
            externalId="ext-123",
            info=DeviceInfo(
                name="Smart Plug",
                brand="Tibber",
                model="TP-001",
            ),
            supportedHistory=SupportedHistory(resolutions=["HOURLY", "DAILY"]),
        )
        assert device.id == "device-123"
        assert device.external_id == "ext-123"
        assert device.name == "Smart Plug"
        assert device.brand == "Tibber"
        assert device.model == "TP-001"
        assert device.supported_history.resolutions == ["HOURLY", "DAILY"]


class TestHistoricalDataPoint:
    """Tests for HistoricalDataPoint model."""

    def test_historical_data_point_with_timestamp(self):
        """HistoricalDataPoint validates timestamp and values."""
        data_point = HistoricalDataPoint(
            timestamp=datetime(2025, 12, 3, 10, 0, 0),
            values={"power": 1200, "energy": 2.5},
        )
        assert data_point.timestamp.year == 2025
        assert data_point.values["power"] == 1200


class TestPageInfo:
    """Tests for PageInfo model (cursor-based pagination)."""

    def test_page_info_with_cursors(self):
        """PageInfo model handles cursor-based pagination."""
        page_info = PageInfo(
            has_next_page=True,
            has_previous_page=False,
            start_cursor="cursor-start",
            end_cursor="cursor-end",
        )
        assert page_info.has_next_page is True
        assert page_info.end_cursor == "cursor-end"

    def test_page_info_cursors_can_be_none(self):
        """PageInfo allows None cursors."""
        page_info = PageInfo(
            has_next_page=False,
            has_previous_page=False,
            start_cursor=None,
            end_cursor=None,
        )
        assert page_info.start_cursor is None


class TestHistoryResponse:
    """Tests for HistoryResponse model."""

    def test_history_response_with_data_and_pagination(self):
        """HistoryResponse combines data points and pagination info."""
        response = HistoryResponse(
            data=[
                HistoricalDataPoint(
                    timestamp=datetime(2025, 12, 3, 10, 0, 0),
                    values={"power": 1200},
                ),
                HistoricalDataPoint(
                    timestamp=datetime(2025, 12, 3, 11, 0, 0),
                    values={"power": 1300},
                ),
            ],
            page_info=PageInfo(
                has_next_page=True,
                has_previous_page=False,
                start_cursor="c1",
                end_cursor="c2",
            ),
        )
        assert len(response.data) == 2
        assert response.page_info.has_next_page is True
