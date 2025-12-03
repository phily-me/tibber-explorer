"""Tests for smart ID resolution (fuzzy matching by name/prefix)."""

from unittest.mock import Mock

import pytest

from tibber_explorer.cli_utils import (
    ValidationError,
    resolve_device,
    resolve_home,
    resolve_metric,
)
from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory


class TestResolveHome:
    """Test home resolution by name or ID prefix."""

    def test_exact_home_name_match(self):
        """Test that exact home name matches (case-insensitive)."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="EFPS13"),
            Home(id="home-456", name="DDBS05"),
        ]

        result = resolve_home("EFPS13", mock_api)

        assert result.id == "home-123"
        assert result.name == "EFPS13"

    def test_home_name_case_insensitive(self):
        """Test that home name matching is case-insensitive."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="EFPS13"),
        ]

        result = resolve_home("efps13", mock_api)

        assert result.id == "home-123"

    def test_home_id_prefix_match(self):
        """Test that home ID prefix matching works."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-abcdef123456", name="Test Home"),
        ]

        result = resolve_home("home-abc", mock_api)

        assert result.id == "home-abcdef123456"

    def test_home_id_full_match(self):
        """Test that full home ID works (backward compatibility)."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Test Home"),
        ]

        result = resolve_home("home-123", mock_api)

        assert result.id == "home-123"

    def test_home_not_found_raises_error_with_suggestions(self):
        """Test that non-existent home raises error with available homes."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="EFPS13"),
            Home(id="home-456", name="DDBS05"),
        ]

        with pytest.raises(ValidationError) as exc_info:
            resolve_home("INVALID", mock_api)

        error_msg = str(exc_info.value)
        assert "not found" in error_msg.lower()
        # Should suggest available homes
        assert "EFPS13" in error_msg or "DDBS05" in error_msg

    def test_no_homes_available_raises_error(self):
        """Test that empty homes list raises helpful error."""
        mock_api = Mock()
        mock_api.get_homes.return_value = []

        with pytest.raises(ValidationError, match="[Nn]o homes"):
            resolve_home("test", mock_api)

    def test_ambiguous_home_prefix_raises_error(self):
        """Test that ambiguous ID prefix raises error with matches."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-abc123", name="Home A"),
            Home(id="home-abc456", name="Home B"),
        ]

        with pytest.raises(ValidationError) as exc_info:
            resolve_home("home-abc", mock_api)

        error_msg = str(exc_info.value)
        assert "ambiguous" in error_msg.lower() or "multiple" in error_msg.lower()


class TestResolveDevice:
    """Test device resolution by name or ID prefix."""

    def test_exact_device_name_match_single_home(self):
        """Test exact device name match when device is unique."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
        ]
        mock_api.get_devices.return_value = [
            Device(
                id="device-abc",
                info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        result = resolve_device("EF-GZ3E", mock_api)

        assert result.id == "device-abc"
        assert result.info.name == "EF-GZ3E"

    def test_device_name_case_insensitive(self):
        """Test that device name matching is case-insensitive."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
        ]
        mock_api.get_devices.return_value = [
            Device(
                id="device-abc",
                info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        result = resolve_device("ef-gz3e", mock_api)

        assert result.id == "device-abc"

    def test_device_name_with_home_id_disambiguation(self):
        """Test device name with home_id when device exists in multiple homes."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
            Home(id="home-456", name="Home2"),
        ]
        # Same device name in different homes
        mock_api.get_devices.side_effect = lambda home_id: (
            [
                Device(
                    id="device-abc",
                    info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                    supported_history=SupportedHistory(resolutions=["HOURLY"]),
                )
            ]
            if home_id == "home-123"
            else [
                Device(
                    id="device-xyz",
                    info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                    supported_history=SupportedHistory(resolutions=["HOURLY"]),
                )
            ]
        )

        result = resolve_device("EF-GZ3E", mock_api, home_id="home-123")

        assert result.id == "device-abc"

    def test_device_name_ambiguous_without_home_id_raises_error(self):
        """Test that ambiguous device name without home_id raises error."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="EFPS13"),
            Home(id="home-456", name="DDBS05"),
        ]
        # Same device name in both homes
        mock_api.get_devices.return_value = [
            Device(
                id="device-abc",
                info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        with pytest.raises(ValidationError) as exc_info:
            resolve_device("EF-GZ3E", mock_api)

        error_msg = str(exc_info.value)
        assert "ambiguous" in error_msg.lower() or "multiple" in error_msg.lower()
        assert "--home" in error_msg.lower()  # Should suggest using --home flag

    def test_device_id_prefix_match(self):
        """Test that device ID prefix matching works."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
        ]
        mock_api.get_devices.return_value = [
            Device(
                id="aHl1bmRhaSB2ZWhpY2xlOjQ5Zjk2MjU",
                info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        result = resolve_device("aHl1bmRh", mock_api)

        assert result.id == "aHl1bmRhaSB2ZWhpY2xlOjQ5Zjk2MjU"

    def test_device_id_full_match(self):
        """Test that full device ID works (backward compatibility)."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
        ]
        mock_api.get_devices.return_value = [
            Device(
                id="device-abc123",
                info=DeviceInfo(name="Test Device", brand="Brand", model="Model"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        result = resolve_device("device-abc123", mock_api)

        assert result.id == "device-abc123"

    def test_device_not_found_raises_error_with_suggestions(self):
        """Test that non-existent device raises error with available devices."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [
            Home(id="home-123", name="Home1"),
        ]
        mock_api.get_devices.return_value = [
            Device(
                id="device-abc",
                info=DeviceInfo(name="Device1", brand="Brand", model="Model"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
            Device(
                id="device-xyz",
                info=DeviceInfo(name="Device2", brand="Brand", model="Model"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        with pytest.raises(ValidationError) as exc_info:
            resolve_device("INVALID", mock_api)

        error_msg = str(exc_info.value)
        assert "not found" in error_msg.lower()
        # Should suggest available devices
        assert "Device1" in error_msg or "Device2" in error_msg


class TestResolveMetric:
    """Test metric resolution by name or prefix."""

    def test_exact_metric_name_match(self):
        """Test exact metric name match."""
        available_metrics = ["temperature", "humidity", "battery"]

        result = resolve_metric("temperature", available_metrics)

        assert result == "temperature"

    def test_metric_name_case_insensitive(self):
        """Test that metric matching is case-insensitive."""
        available_metrics = ["temperature", "humidity"]

        result = resolve_metric("TEMPERATURE", available_metrics)

        assert result == "temperature"

    def test_metric_prefix_match(self):
        """Test that metric prefix matching works."""
        available_metrics = ["temperature", "humidity", "battery"]

        result = resolve_metric("temp", available_metrics)

        assert result == "temperature"

    def test_metric_short_prefix_match(self):
        """Test that short prefix works (e.g., 'h' for humidity)."""
        available_metrics = ["humidity", "battery"]

        result = resolve_metric("h", available_metrics)

        assert result == "humidity"

    def test_ambiguous_metric_prefix_raises_error(self):
        """Test that ambiguous prefix raises error with matches."""
        available_metrics = ["temperature", "temperatureMin", "temperatureMax"]

        with pytest.raises(ValidationError) as exc_info:
            resolve_metric("temp", available_metrics)

        error_msg = str(exc_info.value)
        assert "ambiguous" in error_msg.lower() or "multiple" in error_msg.lower()
        # Should show the matching metrics
        assert "temperature" in error_msg.lower()

    def test_metric_not_found_raises_error_with_suggestions(self):
        """Test that non-existent metric raises error with available metrics."""
        available_metrics = ["temperature", "humidity", "battery"]

        with pytest.raises(ValidationError) as exc_info:
            resolve_metric("invalid", available_metrics)

        error_msg = str(exc_info.value)
        assert "not found" in error_msg.lower()
        # Should suggest available metrics
        assert "temperature" in error_msg or "humidity" in error_msg

    def test_empty_metrics_list_raises_error(self):
        """Test that empty metrics list raises helpful error."""
        available_metrics = []

        with pytest.raises(ValidationError, match="[Nn]o metrics"):
            resolve_metric("test", available_metrics)
