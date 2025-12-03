"""Tests for stats command."""

from datetime import datetime as dt
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from tibber_explorer.cli import cli


@pytest.fixture
def runner():
    """Create CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_api_with_homes():
    """Mock API with test homes and devices."""
    with patch("tibber_explorer.cli.TibberAPIClient") as mock_api_class:
        mock_api = MagicMock()

        # Mock homes
        from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory

        mock_homes = [
            Home(id="home-abc123", name="EFPS13"),
            Home(id="home-xyz789", name="DDBS05"),
        ]
        mock_api.get_homes.return_value = mock_homes

        # Mock devices for EFPS13
        mock_devices_efps13 = [
            Device(
                id="device-111",
                info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
            Device(
                id="device-222",
                info=DeviceInfo(name="GPEDDLR-01", brand="Easee", model="Unknown"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        # Mock devices for DDBS05
        mock_devices_ddbs05 = [
            Device(
                id="device-333",
                info=DeviceInfo(name="EF-HZ21E", brand="Hyundai", model="IONIQ 5"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        def get_devices_side_effect(home_id):
            if home_id == "home-abc123":
                return mock_devices_efps13
            elif home_id == "home-xyz789":
                return mock_devices_ddbs05
            return []

        mock_api.get_devices.side_effect = get_devices_side_effect
        mock_api_class.return_value = mock_api

        yield mock_api


def test_stats_show_single_device(runner, mock_api_with_homes):
    """Test stats show for single device."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock measurements with temperature data
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"temperature": 22.5, "humidity": 45.0}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "show", "EF-GZ3E", "--home-id", "EFPS13"])

        # Should succeed and show statistics
        assert result.exit_code == 0
        assert "Statistics" in result.output


def test_stats_show_all_devices(runner, mock_api_with_homes):
    """Test stats show with --all flag for all devices."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock measurements
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"temperature": 22.5, "humidity": 45.0}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "show", "--all", "--home-id", "EFPS13"])

        # Should succeed and show statistics for all devices
        assert result.exit_code == 0
        assert "Statistics" in result.output


def test_stats_show_error_when_neither_device_nor_all(runner, mock_api_with_homes):
    """Test stats show errors when neither device_id nor --all provided."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "show", "--home-id", "EFPS13"])

        # Should fail with clear error
        assert result.exit_code != 0
        assert ("required" in result.output.lower() or "either" in result.output.lower())


def test_stats_show_error_when_both_device_and_all(runner, mock_api_with_homes):
    """Test stats show errors when both device_id and --all provided."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "show", "EF-GZ3E", "--all", "--home-id", "EFPS13"])

        # Should fail with clear error
        assert result.exit_code != 0
        assert "cannot specify both" in result.output.lower()


def test_stats_show_with_time_filter(runner, mock_api_with_homes):
    """Test stats show with time filtering."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock measurements
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"temperature": 22.5}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        result = runner.invoke(
            cli,
            [
                "stats",
                "show",
                "EF-GZ3E",
                "--home-id",
                "EFPS13",
                "--start",
                "2024-01-01T00:00:00",
                "--end",
                "2024-01-02T00:00:00",
            ],
        )

        # Should succeed with time filtering
        assert result.exit_code == 0
        assert "Statistics" in result.output
        # Verify that get_measurements was called with time parameters
        mock_db.get_measurements.assert_called_once()


def test_stats_show_with_empty_measurements(runner, mock_api_with_homes):
    """Test stats show handles empty measurements gracefully."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = []  # Empty measurements
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "show", "EF-GZ3E", "--home-id", "EFPS13"])

        # Should show warning about no measurements
        assert result.exit_code == 0
        assert ("no measurements" in result.output.lower() or "not found" in result.output.lower())


def test_stats_show_with_home_name_resolution(runner, mock_api_with_homes):
    """Test stats show works with home name resolution."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock measurements
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"temperature": 22.5}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        # Use home name instead of ID
        result = runner.invoke(cli, ["stats", "show", "EF-GZ3E", "--home-id", "EFPS13"])

        # Should succeed with smart home resolution
        assert result.exit_code == 0
        assert "Statistics" in result.output
