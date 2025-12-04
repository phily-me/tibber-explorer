"""Tests for CLI interface."""

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from tibber_explorer.cli import cli


@pytest.fixture
def runner():
    """Create CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_config(tmp_path):
    """Mock configuration with temporary directories."""
    with patch("tibber_explorer.cli.TibberConfig") as mock_config_class:
        mock_config = MagicMock()
        mock_config.client_id = "test-client-id"
        mock_config.client_secret = "test-client-secret"
        mock_config.redirect_uri = "http://localhost:8080/callback"
        mock_config.api_base_url = "https://data-api.tibber.com/v1"
        mock_config_class.return_value = mock_config
        yield mock_config


@pytest.fixture
def mock_token_manager(tmp_path):
    """Mock token manager."""
    with patch("tibber_explorer.cli.TokenManager") as mock_tm_class:
        mock_tm = MagicMock()
        mock_tm.token_file = tmp_path / "token.json"
        mock_tm.load_token.return_value = None  # Not authenticated by default
        mock_tm_class.return_value = mock_tm
        yield mock_tm


# Phase 1: Foundation & Authentication Tests


def test_cli_entry_point_exists(runner):
    """CLI can be invoked."""
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Tibber Explorer" in result.output or "Usage:" in result.output


def test_config_show_displays_configuration(runner, mock_config, mock_token_manager, tmp_path):
    """Config show command displays both configuration and system information."""
    with (
        patch("tibber_explorer.cli.get_data_dir", return_value=tmp_path / "data"),
        patch("tibber_explorer.cli.get_cache_dir", return_value=tmp_path / "cache"),
        patch("tibber_explorer.cli.Database"),
    ):
        result = runner.invoke(cli, ["config"])

        assert result.exit_code == 0
        # Should display configuration
        assert "client" in result.output.lower() or "configuration" in result.output.lower()
        # Should also display system information
        assert "data" in result.output.lower() or "cache" in result.output.lower()


def test_auth_status_when_not_authenticated(runner, mock_config, mock_token_manager):
    """Auth status without token."""
    with (
        patch("tibber_explorer.cli.get_data_dir"),
        patch("tibber_explorer.cli.get_cache_dir"),
        patch("tibber_explorer.cli.Database"),
    ):
        # Token manager returns None (not authenticated)
        mock_token_manager.load_token.return_value = None

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        assert (
            "not authenticated" in result.output.lower() or "not logged in" in result.output.lower()
        )


def test_auth_login_starts_oauth_flow(runner, mock_config, mock_token_manager):
    """Auth login initiates OAuth (mocked)."""
    with (
        patch("tibber_explorer.cli.get_data_dir"),
        patch("tibber_explorer.cli.get_cache_dir"),
        patch("tibber_explorer.cli.Database"),
        patch("tibber_explorer.cli.start_oauth_flow") as mock_oauth,
    ):
        # Mock OAuth flow
        mock_oauth.return_value = ("test-code", "test-state")

        # Mock the OAuthClient in the cli module
        with patch("tibber_explorer.cli.OAuthClient") as mock_oauth_client_class:
            mock_oauth_client = MagicMock()
            mock_oauth_client.exchange_code_for_token.return_value = {
                "access_token": "test-token",
                "refresh_token": "test-refresh",
                "expires_at": 9999999999,
            }
            mock_oauth_client.load_token.return_value = None
            mock_oauth_client_class.return_value = mock_oauth_client

            result = runner.invoke(cli, ["auth", "login"])

            # Should start OAuth flow
            assert mock_oauth.called or result.exit_code == 0


def test_auth_login_saves_token(runner, mock_config, mock_token_manager):
    """Auth login persists token."""
    with (
        patch("tibber_explorer.cli.get_data_dir"),
        patch("tibber_explorer.cli.get_cache_dir"),
        patch("tibber_explorer.cli.Database"),
        patch("tibber_explorer.cli.start_oauth_flow") as mock_oauth,
    ):
        mock_oauth.return_value = ("test-code", "test-state")

        with patch("tibber_explorer.cli.OAuthClient") as mock_oauth_client_class:
            mock_oauth_client = MagicMock()
            token_data = {
                "access_token": "test-token",
                "refresh_token": "test-refresh",
                "expires_at": 9999999999,
            }
            mock_oauth_client.exchange_code_for_token.return_value = token_data
            mock_oauth_client.load_token.return_value = None
            mock_oauth_client_class.return_value = mock_oauth_client

            runner.invoke(cli, ["auth", "login"])

            # Token should be saved via exchange
            assert mock_oauth_client.exchange_code_for_token.called


def test_auth_logout_removes_token(runner, mock_config, mock_token_manager):
    """Auth logout clears token."""
    with (
        patch("tibber_explorer.cli.get_data_dir"),
        patch("tibber_explorer.cli.get_cache_dir"),
        patch("tibber_explorer.cli.Database"),
    ):
        # Mock token file
        mock_file = MagicMock()
        mock_file.exists.return_value = True
        mock_token_manager.token_file = mock_file

        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        # Should indicate logout
        assert "logout" in result.output.lower() or "logged out" in result.output.lower()


def test_auth_refresh_updates_token(runner, mock_config, mock_token_manager):
    """Auth refresh works (mocked)."""
    with (
        patch("tibber_explorer.cli.get_data_dir"),
        patch("tibber_explorer.cli.get_cache_dir"),
        patch("tibber_explorer.cli.Database"),
    ):
        # Set up existing token
        existing_token = {
            "access_token": "old-token",
            "refresh_token": "refresh-token",
            "expires_at": 1234567890,
        }
        mock_token_manager.load_token.return_value = existing_token

        with patch("tibber_explorer.cli.OAuthClient") as mock_oauth_client_class:
            mock_oauth_client = MagicMock()
            new_token = {
                "access_token": "new-token",
                "refresh_token": "new-refresh",
                "expires_at": 9999999999,
            }
            mock_oauth_client.refresh_access_token.return_value = new_token
            mock_oauth_client_class.return_value = mock_oauth_client

            result = runner.invoke(cli, ["auth", "refresh"])

            # Should call refresh
            assert mock_oauth_client.refresh_access_token.called or result.exit_code == 0


# =============================================================================
# Phase 3: Smart Resolution Integration Tests
# =============================================================================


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


def test_devices_list_with_home_name(runner, mock_api_with_homes):
    """Test devices list with home name (smart resolution)."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        # Setup authenticated context
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["devices", "EFPS13"])

        # Should succeed and show devices
        assert result.exit_code == 0
        assert "EF-GZ3E" in result.output or "GPEDDLR-01" in result.output


def test_devices_list_with_home_name_case_insensitive(runner, mock_api_with_homes):
    """Test devices list with lowercase home name."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["devices", "efps13"])

        # Should succeed with case-insensitive match
        assert result.exit_code == 0
        assert "EF-GZ3E" in result.output or "GPEDDLR-01" in result.output


def test_devices_list_with_invalid_home_shows_suggestions(runner, mock_api_with_homes):
    """Test devices list with invalid home shows available homes."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["devices", "INVALID"])

        # Should fail with helpful error
        assert result.exit_code != 0
        assert "not found" in result.output.lower()
        # Should suggest available homes
        assert "EFPS13" in result.output or "DDBS05" in result.output


# =============================================================================
# Phase 3: homes list command tests
# =============================================================================


def test_homes_list_displays_homes(runner, mock_api_with_homes):
    """Test homes list displays all homes."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["homes"])

        # Should succeed and show homes
        assert result.exit_code == 0
        assert "EFPS13" in result.output
        assert "DDBS05" in result.output


def test_homes_list_with_full_id_option(runner, mock_api_with_homes):
    """Test homes list with --full-id shows complete IDs."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["homes", "--full-id"])

        # Should succeed and show full IDs
        assert result.exit_code == 0
        assert "home-abc123" in result.output
        assert "home-xyz789" in result.output


def test_homes_list_empty_shows_helpful_message(runner):
    """Test homes list with no homes shows helpful message."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        mock_api = MagicMock()
        mock_api.get_homes.return_value = []
        ctx.get_api_client.return_value = mock_api
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["homes"])

        # Should succeed but show no homes
        assert result.exit_code == 0
        assert "no homes" in result.output.lower() or "0" in result.output


# =============================================================================
# Phase 3: data export command tests
# =============================================================================


def test_data_export_with_home_and_device_names(runner, mock_api_with_homes, tmp_path):
    """Test data export with home name and device name (smart resolution)."""
    from datetime import datetime as dt

    from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory

    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with proper measurement structures
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"battery_percentage": 85.0}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        # Mock resolve_home and resolve_device to avoid API calls
        mock_home = Home(id="home-abc123", name="EFPS13")
        mock_device = Device(
            id="device-111",
            info=DeviceInfo(name="EF-GZ3E", brand="Hyundai", model="IONIQ 5"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )

        with patch("tibber_explorer.cli.resolve_home", return_value=mock_home):
            with patch("tibber_explorer.cli.resolve_device", return_value=mock_device):
                output_file = tmp_path / "export.csv"
                result = runner.invoke(
                    cli, ["export", "EFPS13", "EF-GZ3E", "-o", str(output_file)]
                )

                # Should succeed
                assert result.exit_code == 0
                # Should show file info with absolute path
                assert "export.csv" in result.output or str(output_file) in result.output


def test_data_export_with_invalid_device_shows_error(runner, mock_api_with_homes, tmp_path):
    """Test data export with invalid device name shows helpful error."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        ctx.database = MagicMock()
        mock_ctx.return_value = ctx

        result = runner.invoke(
            cli, ["export", "EFPS13", "INVALID-DEVICE", "-o", str(tmp_path / "out.csv")]
        )

        # Should fail with helpful error
        assert result.exit_code != 0
        assert "not found" in result.output.lower()
        # Should suggest available devices
        assert "EF-GZ3E" in result.output or "GPEDDLR-01" in result.output


# =============================================================================
# Phase 3: viz plot command tests
# =============================================================================


def test_viz_plot_with_metric_prefix_resolution(runner, mock_api_with_homes, tmp_path):
    """Test viz plot with metric prefix (e.g., 'temp' → 'temperature')."""
    from datetime import datetime as dt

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

        output_file = tmp_path / "plot.html"

        with patch("tibber_explorer.visualization.Visualizer") as mock_viz:
            mock_viz_instance = MagicMock()
            mock_viz.return_value = mock_viz_instance

            result = runner.invoke(
                cli, ["viz", "plot", "EFPS13", "EF-GZ3E", "temp", "-o", str(output_file)]
            )

            # Should succeed with metric prefix resolution
            assert result.exit_code == 0 or "temperature" in result.output


def test_viz_plot_with_invalid_metric_shows_suggestions(runner, mock_api_with_homes):
    """Test viz plot with invalid metric shows available metrics."""
    from datetime import datetime as dt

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

        result = runner.invoke(
            cli, ["viz", "plot", "EFPS13", "EF-GZ3E", "invalid_metric"]
        )

        # Should fail with helpful error or show available metrics
        assert "not found" in result.output.lower() or "temperature" in result.output.lower()


def test_viz_plot_with_multiple_metrics(runner, mock_api_with_homes, tmp_path):
    """Test viz plot with --metrics flag for multiple metrics."""
    from datetime import datetime as dt

    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock measurements with multiple metrics
        mock_measurement = MagicMock()
        mock_measurement.timestamp = dt.fromisoformat("2024-01-01T00:00:00")
        mock_measurement.values = {"temperature": 22.5, "humidity": 45.0, "power": 1500.0}

        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        output_file = tmp_path / "plot.html"

        with patch("tibber_explorer.visualization.Visualizer") as mock_viz:
            mock_viz_instance = MagicMock()
            mock_viz.return_value = mock_viz_instance

            result = runner.invoke(
                cli,
                [
                    "viz",
                    "plot",
                    "EFPS13",
                    "EF-GZ3E",
                    "--metrics",
                    "temp,humidity",
                    "-o",
                    str(output_file),
                ],
            )

            # Should succeed with multi-metric plot
            assert result.exit_code == 0
            # Verify create_multi_metric_plot was called
            mock_viz_instance.create_multi_metric_plot.assert_called_once()


def test_viz_plot_error_when_both_metric_and_metrics_provided(runner, mock_api_with_homes):
    """Test viz plot errors when both METRIC and --metrics are provided."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_ctx.return_value = ctx

        result = runner.invoke(
            cli, ["viz", "plot", "EFPS13", "EF-GZ3E", "temp", "--metrics", "humidity"]
        )

        # Should fail with clear error
        assert result.exit_code != 0
        assert "cannot specify both" in result.output.lower()


def test_viz_plot_error_when_neither_metric_nor_metrics_provided(runner, mock_api_with_homes):
    """Test viz plot errors when neither METRIC nor --metrics are provided."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["viz", "plot", "EFPS13", "EF-GZ3E"])

        # Should show usage error
        assert result.exit_code != 0
        assert ("missing required arguments" in result.output.lower() or "usage" in result.output.lower())
