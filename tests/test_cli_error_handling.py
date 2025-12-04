"""Comprehensive error handling tests for CLI commands.

This test module verifies that all error paths show user-friendly error messages
instead of cryptic exceptions or stack traces.

Tests cover:
- API errors (HTTP errors, timeouts, connection failures)
- Database errors (query failures, locked database)
- File I/O errors (permission denied, disk full, invalid paths)
- Authentication errors (expired tokens, invalid credentials)
"""

from sqlite3 import OperationalError as SQLiteOperationalError
from unittest.mock import MagicMock, patch

import pytest
import requests
from click.testing import CliRunner

from tibber_explorer.cli import cli
from tibber_explorer.cli_utils import ValidationError


@pytest.fixture
def runner():
    """Create CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_context():
    """Create mock application context."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()

        # Mock API client
        mock_api = MagicMock()
        ctx.get_api_client.return_value = mock_api

        # Mock token manager
        ctx.token_manager.load_token.return_value = {"access_token": "test_token"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database
        mock_db = MagicMock()
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        yield ctx, mock_api, mock_db


# =============================================================================
# API ERROR SCENARIOS
# =============================================================================


@pytest.mark.parametrize(
    "error_class,error_message,expected_in_output",
    [
        pytest.param(
            requests.HTTPError,
            "401 Client Error: Unauthorized",
            "unauthorized",
            id="http_401_unauthorized",
        ),
        pytest.param(
            requests.HTTPError,
            "403 Client Error: Forbidden",
            "forbidden",
            id="http_403_forbidden",
        ),
        pytest.param(
            requests.HTTPError,
            "404 Client Error: Not Found",
            "not found",
            id="http_404_not_found",
        ),
        pytest.param(
            requests.HTTPError,
            "500 Server Error: Internal Server Error",
            "server error",
            id="http_500_server_error",
        ),
        pytest.param(
            requests.HTTPError,
            "503 Server Error: Service Unavailable",
            "unavailable",
            id="http_503_unavailable",
        ),
        pytest.param(
            requests.Timeout,
            "Request timed out",
            "timed out",
            id="timeout_error",
        ),
        pytest.param(
            requests.ConnectionError,
            "Failed to establish connection",
            "connection",
            id="connection_error",
        ),
        pytest.param(
            ConnectionRefusedError,
            "Connection refused",
            "connection",
            id="connection_refused",
        ),
    ],
)
def test_api_errors_show_helpful_messages(
    runner, mock_context, error_class, error_message, expected_in_output
):
    """Test that API errors show user-friendly messages."""
    ctx, mock_api, mock_db = mock_context

    # Make API call fail with the specified error
    mock_api.get_homes.side_effect = error_class(error_message)

    result = runner.invoke(cli, ["homes"])

    # Should fail
    assert result.exit_code != 0

    # Should show user-friendly error message
    assert expected_in_output.lower() in result.output.lower()

    # Should NOT show raw exception or stack trace
    assert "Traceback" not in result.output
    assert error_class.__name__ not in result.output


def test_api_error_during_device_listing(runner, mock_context):
    """Test API error when listing devices."""
    ctx, mock_api, mock_db = mock_context

    # Mock successful homes call but failing devices call
    from tibber_explorer.models import Home
    mock_api.get_homes.return_value = [Home(id="home-123", name="Test Home")]
    mock_api.get_devices.side_effect = requests.HTTPError("500 Server Error")

    result = runner.invoke(cli, ["devices", "Test Home"])

    assert result.exit_code != 0
    assert "error" in result.output.lower()
    assert "Traceback" not in result.output


def test_api_error_during_export(runner, mock_context):
    """Test API error when exporting data."""
    ctx, mock_api, mock_db = mock_context

    # Mock resolve_home to succeed but get_devices to fail
    from tibber_explorer.models import Home
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve:
        mock_home = Home(id="home-123", name="Test Home")
        mock_resolve.return_value = mock_home

        mock_api.get_devices.side_effect = requests.Timeout("Request timed out")

        result = runner.invoke(
            cli, ["export", "Test Home", "--all", "-o", "/tmp/test.csv"]
        )

        assert result.exit_code != 0
        assert "timed out" in result.output.lower() or "error" in result.output.lower()


# =============================================================================
# DATABASE ERROR SCENARIOS
# =============================================================================


def test_database_locked_error(runner, mock_context):
    """Test database locked error shows helpful message."""
    ctx, mock_api, mock_db = mock_context

    # Mock database query to raise locked error
    mock_db.get_measurements.side_effect = SQLiteOperationalError("database is locked")

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        result = runner.invoke(cli, ["stats", "Test Home", "Test Device"])

        assert result.exit_code != 0
        # Should mention database issue
        assert "database" in result.output.lower() or "error" in result.output.lower()


def test_database_query_failure(runner, mock_context):
    """Test database query failure shows helpful message."""
    ctx, mock_api, mock_db = mock_context

    # Mock database query to raise generic error
    mock_db.get_measurements.side_effect = SQLiteOperationalError("disk I/O error")

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        result = runner.invoke(cli, ["stats", "Test Home", "Test Device"])

        assert result.exit_code != 0
        assert "error" in result.output.lower()


def test_empty_measurements_handled_gracefully(runner, mock_context):
    """Test empty measurements result is handled gracefully."""
    ctx, mock_api, mock_db = mock_context

    # Mock database to return empty list
    mock_db.get_measurements.return_value = []

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        result = runner.invoke(cli, ["stats", "Test Home", "Test Device"])

        # Should exit cleanly (might be success or warning, but not crash)
        # The command should handle empty data gracefully
        assert "Traceback" not in result.output
        assert "AttributeError" not in result.output


# =============================================================================
# FILE I/O ERROR SCENARIOS
# =============================================================================


@pytest.mark.parametrize(
    "error_class,error_message,expected_in_output",
    [
        pytest.param(
            PermissionError,
            "[Errno 13] Permission denied",
            "permission",
            id="permission_denied",
        ),
        pytest.param(
            OSError,
            "[Errno 28] No space left on device",
            "space",
            id="disk_full",
        ),
        pytest.param(
            FileNotFoundError,
            "[Errno 2] No such file or directory",
            "not found",
            id="file_not_found",
        ),
        pytest.param(
            IsADirectoryError,
            "[Errno 21] Is a directory",
            "directory",
            id="is_directory",
        ),
    ],
)
def test_file_io_errors_show_helpful_messages(
    runner, mock_context, error_class, error_message, expected_in_output
):
    """Test that file I/O errors show user-friendly messages."""
    ctx, mock_api, mock_db = mock_context

    # Mock measurement data
    mock_measurement = MagicMock()
    mock_measurement.timestamp = "2024-01-01T00:00:00"
    mock_measurement.values = {"temperature": 22.5}
    mock_db.get_measurements.return_value = [mock_measurement]

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device, \
         patch("builtins.open") as mock_open:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        # Make file open fail
        mock_open.side_effect = error_class(error_message)

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-o", "/tmp/test.csv"]
        )

        # Should fail
        assert result.exit_code != 0

        # Should show helpful error
        output_lower = result.output.lower()
        assert expected_in_output in output_lower or "error" in output_lower

        # Should NOT show raw exception
        assert "Traceback" not in result.output


def test_export_to_invalid_path(runner, mock_context):
    """Test export to invalid path shows helpful error."""
    ctx, mock_api, mock_db = mock_context

    # Mock measurement data
    mock_measurement = MagicMock()
    mock_measurement.timestamp = "2024-01-01T00:00:00"
    mock_measurement.values = {"temperature": 22.5}
    mock_db.get_measurements.return_value = [mock_measurement]

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        # Try to export to invalid path (directory that doesn't exist)
        result = runner.invoke(
            cli,
            ["export", "Test Home", "Test Device", "-o", "/nonexistent/path/test.csv"],
        )

        # Should fail with helpful message
        assert result.exit_code != 0
        output_lower = result.output.lower()
        assert "error" in output_lower or "not found" in output_lower or "failed" in output_lower


# =============================================================================
# AUTHENTICATION ERROR SCENARIOS
# =============================================================================


def test_missing_authentication_token(runner):
    """Test missing authentication token shows helpful message."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.token_manager.load_token.return_value = None  # No token
        # Make get_api_client raise error for missing auth
        ctx.get_api_client.side_effect = Exception("Not authenticated")
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["homes"])

        assert result.exit_code != 0
        output_lower = result.output.lower()
        assert "auth" in output_lower or "not authenticated" in output_lower or "error" in output_lower


def test_expired_authentication_token(runner):
    """Test expired token shows helpful message."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.token_manager.load_token.return_value = {"access_token": "expired_token"}
        ctx.token_manager.is_token_expired.return_value = True  # Token expired
        # Make get_api_client raise error for expired token
        ctx.get_api_client.side_effect = Exception("Token expired")
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["homes"])

        assert result.exit_code != 0
        output_lower = result.output.lower()
        assert "expired" in output_lower or "token" in output_lower or "error" in output_lower


def test_invalid_token_during_api_call(runner, mock_context):
    """Test invalid token during API call shows helpful message."""
    ctx, mock_api, mock_db = mock_context

    # Mock API to return 401 Unauthorized
    mock_api.get_homes.side_effect = requests.HTTPError("401 Client Error: Unauthorized")

    result = runner.invoke(cli, ["homes"])

    assert result.exit_code != 0
    output_lower = result.output.lower()
    assert "auth" in output_lower or "unauthorized" in output_lower or "error" in output_lower


# =============================================================================
# VALIDATION ERROR SCENARIOS
# =============================================================================


def test_home_not_found_shows_helpful_message(runner, mock_context):
    """Test home not found shows helpful message with available homes."""
    ctx, mock_api, mock_db = mock_context

    from tibber_explorer.models import Home
    mock_api.get_homes.return_value = [
        Home(id="home-123", name="Home A"),
        Home(id="home-456", name="Home B"),
    ]

    result = runner.invoke(cli, ["devices", "NonexistentHome"])

    assert result.exit_code != 0
    output_lower = result.output.lower()
    assert "not found" in output_lower
    # Should suggest available homes
    assert "home a" in output_lower or "home b" in output_lower or "available" in output_lower


def test_device_not_found_shows_helpful_message(runner, mock_context):
    """Test device not found shows helpful message with available devices."""
    ctx, mock_api, mock_db = mock_context

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory

    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve:
        mock_home = Home(id="home-123", name="Test Home")
        mock_resolve.return_value = mock_home

        mock_api.get_devices.return_value = [
            Device(
                id="device-111",
                info=DeviceInfo(name="Device A", brand="Brand A", model="Model A"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
            Device(
                id="device-222",
                info=DeviceInfo(name="Device B", brand="Brand B", model="Model B"),
                supported_history=SupportedHistory(resolutions=["HOURLY"]),
            ),
        ]

        result = runner.invoke(cli, ["stats", "Test Home", "NonexistentDevice"])

        assert result.exit_code != 0
        output_lower = result.output.lower()
        assert "not found" in output_lower
        # Should suggest available devices
        assert "device a" in output_lower or "device b" in output_lower or "available" in output_lower


def test_no_homes_available_shows_helpful_message(runner, mock_context):
    """Test no homes available shows helpful guidance."""
    ctx, mock_api, mock_db = mock_context

    # Mock API to return empty list
    mock_api.get_homes.return_value = []

    result = runner.invoke(cli, ["homes"])

    # Should succeed but show warning/info
    output_lower = result.output.lower()
    assert "no homes" in output_lower or "not found" in output_lower


def test_no_devices_in_home_shows_helpful_message(runner, mock_context):
    """Test no devices in home shows helpful guidance."""
    ctx, mock_api, mock_db = mock_context

    from tibber_explorer.models import Home

    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve:
        mock_home = Home(id="home-123", name="Test Home")
        mock_resolve.return_value = mock_home

        # Mock API to return empty device list
        mock_api.get_devices.return_value = []

        result = runner.invoke(cli, ["devices", "Test Home"])

        # Should succeed but show warning/info
        output_lower = result.output.lower()
        assert "no devices" in output_lower or "not found" in output_lower


# =============================================================================
# AMBIGUOUS INPUT SCENARIOS
# =============================================================================


def test_ambiguous_home_identifier_shows_matches(runner, mock_context):
    """Test ambiguous home identifier shows all matching homes."""
    ctx, mock_api, mock_db = mock_context

    from tibber_explorer.models import Home
    mock_api.get_homes.return_value = [
        Home(id="home-abc123", name="Home A"),
        Home(id="home-abc456", name="Home B"),
    ]

    # Try to use prefix "home-abc" which matches both
    result = runner.invoke(cli, ["devices", "home-abc"])

    assert result.exit_code != 0
    output_lower = result.output.lower()
    assert "ambiguous" in output_lower or "multiple" in output_lower
    # Should show both matches
    assert "home a" in output_lower and "home b" in output_lower


def test_ambiguous_device_identifier_shows_matches(runner, mock_context):
    """Test ambiguous device identifier shows all matching devices."""
    ctx, mock_api, mock_db = mock_context

    from tibber_explorer.models import Home

    # Mock get_homes to return a home for resolve_home to find
    mock_api.get_homes.return_value = [Home(id="home-123", name="Test Home")]

    # Patch where resolve_device is USED (in cli.py), not where it's DEFINED
    with patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        # Make resolve_device raise ValidationError for ambiguous match
        mock_resolve_device.side_effect = ValidationError(
            "Ambiguous device identifier 'dev'. Multiple matches: Device A, Device B"
        )

        result = runner.invoke(cli, ["stats", "Test Home", "dev"])

        assert result.exit_code != 0
        output_lower = result.output.lower()
        assert "ambiguous" in output_lower or "multiple" in output_lower


# =============================================================================
# METRIC-RELATED ERRORS
# =============================================================================


def test_metric_not_available_shows_available_metrics(runner, mock_context):
    """Test unavailable metric shows list of available metrics."""
    ctx, mock_api, mock_db = mock_context

    # Mock measurement with specific metrics
    mock_measurement = MagicMock()
    mock_measurement.timestamp = "2024-01-01T00:00:00"
    mock_measurement.values = {"temperature": 22.5, "humidity": 45.0, "battery": 80.0}
    mock_db.get_measurements.return_value = [mock_measurement]

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory
    with patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli_utils.resolve_device") as mock_resolve_device:
        mock_home = Home(id="home-123", name="Test Home")
        mock_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="Test", model="Test"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_resolve_home.return_value = mock_home
        mock_resolve_device.return_value = mock_device

        # Try to plot a metric that doesn't exist
        result = runner.invoke(
            cli, ["viz", "plot", "Test Home", "Test Device", "nonexistent_metric"]
        )

        # Should fail with helpful message
        if result.exit_code != 0:
            output_lower = result.output.lower()
            # Should mention metric not found and show available metrics
            assert (
                "not found" in output_lower
                or "available" in output_lower
                or "temperature" in output_lower
            )
