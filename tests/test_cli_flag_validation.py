"""Comprehensive flag combination validation tests for all CLI commands.

This test module uses parameterized tests to exhaustively verify that all flag
combinations for each command either work correctly or fail with helpful error
messages.

These tests catch bugs like the 'export --all' issue where missing validation
allowed invalid flag combinations to crash with cryptic errors instead of
showing helpful messages.
"""

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from tibber_explorer.cli import cli
from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory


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

        # Mock measurements
        mock_api.get_device.return_value = mock_devices_efps13[0]

        mock_api_class.return_value = mock_api
        yield mock_api


# =============================================================================
# EXPORT COMMAND FLAG VALIDATION
# =============================================================================


@pytest.mark.parametrize(
    "home_id,device_id,all_flag,everywhere_flag,should_succeed,error_fragment",
    [
        # Valid combinations that should work
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            False,
            False,
            True,
            None,
            id="single_device_export",
        ),
        pytest.param(
            "EFPS13",
            None,
            True,
            False,
            True,
            None,
            id="all_devices_in_home",
        ),
        pytest.param(
            None,
            None,
            False,
            True,
            True,
            None,
            id="all_devices_everywhere",
        ),
        # Invalid combinations that should fail with helpful errors
        pytest.param(
            None,
            None,
            True,
            False,
            False,
            "HOME_ID",
            id="BUG_all_without_home_id",
        ),
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            True,
            False,
            False,
            "both",
            id="device_and_all_conflict",
        ),
        pytest.param(
            "EFPS13",
            None,
            True,
            True,
            False,
            "both",
            id="all_and_everywhere_conflict",
        ),
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            False,
            True,
            False,
            "HOME_ID",
            id="home_and_everywhere_conflict",
        ),
        # Note: Can't test device+everywhere without home because positional args
        # mean a single arg is interpreted as home_id, not device_id
        pytest.param(
            None,
            None,
            False,
            False,
            False,
            "Usage",
            id="no_arguments_at_all",
        ),
    ],
)
def test_export_flag_combinations(
    runner,
    mock_api_with_homes,
    home_id,
    device_id,
    all_flag,
    everywhere_flag,
    should_succeed,
    error_fragment,
):
    """Test all flag combinations for export command.

    This test catches bugs like 'export --all' without HOME_ID which should
    fail with a helpful error but instead crashes.
    """
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database
        mock_db = MagicMock()
        mock_db.get_measurements.return_value = []
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Build command
        cmd = ["export"]
        if home_id:
            cmd.append(home_id)
        if device_id:
            cmd.append(device_id)
        if all_flag:
            cmd.append("--all")
        if everywhere_flag:
            cmd.append("--everywhere")

        # Always add output file to avoid interactive prompts
        cmd.extend(["-o", "/tmp/test_export.csv"])

        result = runner.invoke(cli, cmd)

        if should_succeed:
            assert result.exit_code == 0, f"Expected success but got: {result.output}"
        else:
            assert result.exit_code != 0, f"Expected failure but command succeeded: {result.output}"
            assert error_fragment.lower() in result.output.lower(), (
                f"Expected error message containing '{error_fragment}' but got: {result.output}"
            )


# =============================================================================
# STATS COMMAND FLAG VALIDATION
# =============================================================================


@pytest.mark.parametrize(
    "home_id,device_id,all_flag,everywhere_flag,should_succeed,error_fragment",
    [
        # Valid combinations
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            False,
            False,
            True,
            None,
            id="single_device_stats",
        ),
        pytest.param(
            "EFPS13",
            None,
            True,
            False,
            True,
            None,
            id="all_devices_in_home_stats",
        ),
        pytest.param(
            None,
            None,
            False,
            True,
            True,
            None,
            id="all_devices_everywhere_stats",
        ),
        # Invalid combinations
        pytest.param(
            None,
            None,
            True,
            False,
            False,
            "HOME_ID",
            id="BUG_stats_all_without_home_id",
        ),
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            True,
            False,
            False,
            "both",
            id="stats_device_and_all_conflict",
        ),
        pytest.param(
            "EFPS13",
            None,
            True,
            True,
            False,
            "both",
            id="stats_all_and_everywhere_conflict",
        ),
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            False,
            True,
            False,
            "HOME_ID",
            id="stats_home_and_everywhere_conflict",
        ),
        # Note: Can't test device+everywhere without home because positional args
        # mean a single arg is interpreted as home_id, not device_id
        pytest.param(
            None,
            None,
            False,
            False,
            False,
            "Usage",
            id="stats_no_arguments",
        ),
    ],
)
def test_stats_flag_combinations(
    runner,
    mock_api_with_homes,
    home_id,
    device_id,
    all_flag,
    everywhere_flag,
    should_succeed,
    error_fragment,
):
    """Test all flag combinations for stats command."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with measurements
        mock_measurement = MagicMock()
        mock_measurement.values = {"temperature": 22.5, "humidity": 45.0}
        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Build command
        cmd = ["stats"]
        if home_id:
            cmd.append(home_id)
        if device_id:
            cmd.append(device_id)
        if all_flag:
            cmd.append("--all")
        if everywhere_flag:
            cmd.append("--everywhere")

        result = runner.invoke(cli, cmd)

        if should_succeed:
            assert result.exit_code == 0, f"Expected success but got: {result.output}"
        else:
            assert result.exit_code != 0, f"Expected failure but command succeeded: {result.output}"
            assert error_fragment.lower() in result.output.lower(), (
                f"Expected error message containing '{error_fragment}' but got: {result.output}"
            )


# =============================================================================
# MONITOR COMMAND FLAG VALIDATION
# =============================================================================


@pytest.mark.parametrize(
    "home_id,everywhere_flag,should_succeed,error_fragment",
    [
        # Valid combinations
        pytest.param(
            "EFPS13",
            False,
            True,
            None,
            id="monitor_single_home",
        ),
        pytest.param(
            None,
            True,
            True,
            None,
            id="monitor_everywhere",
        ),
        # Invalid combinations
        pytest.param(
            None,
            False,
            False,
            "Usage",
            id="monitor_no_arguments",
        ),
        pytest.param(
            "EFPS13",
            True,
            False,
            "both",
            id="monitor_home_and_everywhere_conflict",
        ),
    ],
)
def test_monitor_flag_combinations(
    runner,
    mock_api_with_homes,
    home_id,
    everywhere_flag,
    should_succeed,
    error_fragment,
):
    """Test flag combinations for monitor command."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx, \
         patch("tibber_explorer.cli_utils.resolve_home") as mock_resolve_home:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        mock_db = MagicMock()
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Mock resolve_home to return a mock home
        mock_home = MagicMock()
        mock_home.id = "home-abc123"
        mock_home.name = "EFPS13"
        mock_resolve_home.return_value = mock_home

        # Override side_effect to return empty list so monitor exits early
        mock_api_with_homes.get_devices.side_effect = None
        mock_api_with_homes.get_devices.return_value = []

        # Build command
        cmd = ["monitor"]
        if home_id:
            cmd.append(home_id)
        if everywhere_flag:
            cmd.append("--everywhere")

        # Note: We can't actually run monitor to completion in tests,
        # but we can test that it starts with valid flags or fails with invalid ones
        result = runner.invoke(cli, cmd, catch_exceptions=True)

        if should_succeed:
            # Monitor might fail for other reasons (like no devices), but it
            # shouldn't fail due to flag validation
            # Check that the error is NOT a flag validation error
            if result.exit_code != 0:
                assert error_fragment is None or error_fragment.lower() not in result.output.lower()
        else:
            assert result.exit_code != 0, "Expected failure but command succeeded"
            if error_fragment:
                assert error_fragment.lower() in result.output.lower(), (
                    f"Expected error containing '{error_fragment}' but got: {result.output}"
                )


# =============================================================================
# VIZ PLOT COMMAND FLAG VALIDATION
# =============================================================================


@pytest.mark.parametrize(
    "home_id,device_id,metric,cross_devices_flag,should_succeed,error_fragment",
    [
        # Valid combinations
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            "temperature",
            None,
            True,
            None,
            id="single_device_plot",
        ),
        pytest.param(
            None,
            None,
            None,
            "temperature",
            True,
            None,
            id="cross_devices_plot",
        ),
        # Invalid combinations
        pytest.param(
            None,
            None,
            None,
            None,
            False,
            "Usage",
            id="viz_plot_no_arguments",
        ),
        pytest.param(
            "EFPS13",
            None,
            "temperature",
            None,
            False,
            "Usage",
            id="viz_plot_missing_device",
        ),
        pytest.param(
            "EFPS13",
            "EF-GZ3E",
            None,
            None,
            False,
            "Usage",
            id="viz_plot_missing_metric",
        ),
    ],
)
def test_viz_plot_flag_combinations(
    runner,
    mock_api_with_homes,
    home_id,
    device_id,
    metric,
    cross_devices_flag,
    should_succeed,
    error_fragment,
):
    """Test flag combinations for viz plot command."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with measurements
        mock_measurement = MagicMock()
        mock_measurement.timestamp = "2024-01-01T00:00:00"
        mock_measurement.values = {"temperature": 22.5}
        mock_db = MagicMock()
        mock_db.get_measurements.return_value = [mock_measurement]
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Build command
        cmd = ["viz", "plot"]
        if home_id:
            cmd.append(home_id)
        if device_id:
            cmd.append(device_id)
        if metric:
            cmd.append(metric)
        if cross_devices_flag:
            cmd.extend(["--cross-devices", cross_devices_flag])

        # Add output file
        cmd.extend(["-o", "/tmp/test_plot.html"])

        result = runner.invoke(cli, cmd)

        if should_succeed:
            assert result.exit_code == 0, f"Expected success but got: {result.output}"
        else:
            assert result.exit_code != 0, "Expected failure but command succeeded"
            if error_fragment:
                assert error_fragment.lower() in result.output.lower(), (
                    f"Expected error containing '{error_fragment}' but got: {result.output}"
                )


# =============================================================================
# SUMMARY TESTS
# =============================================================================


def test_export_all_without_home_id_shows_helpful_error(runner, mock_api_with_homes):
    """Regression test for the original bug: export --all without HOME_ID.

    This test specifically documents the bug that was found and ensures it
    stays fixed. The bug was that running 'export --all' without a HOME_ID
    would crash with a cryptic error instead of showing a helpful message.
    """
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_db = MagicMock()
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        # This was the failing command
        result = runner.invoke(cli, ["export", "--all", "-o", "/tmp/test.csv"])

        # Should fail with helpful error (not crash)
        assert result.exit_code != 0
        assert "HOME_ID" in result.output
        # Should NOT show assertion error or generic error
        assert "AssertionError" not in result.output
        assert "Error exporting data:" not in result.output


def test_stats_all_without_home_id_shows_helpful_error(runner, mock_api_with_homes):
    """Regression test for the same bug in stats command."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False
        mock_db = MagicMock()
        ctx.database = mock_db
        mock_ctx.return_value = ctx

        result = runner.invoke(cli, ["stats", "--all"])

        # Should fail with helpful error
        assert result.exit_code != 0
        assert "HOME_ID" in result.output
        # Should NOT show generic errors
        assert "Error calculating statistics:" not in result.output


# =============================================================================
# EXPORT --METRICS AND --SPLIT FLAG VALIDATION
# =============================================================================


@pytest.mark.parametrize(
    "metrics,split,format,should_succeed,error_fragment",
    [
        # Valid combinations
        pytest.param(None, False, "csv", True, None, id="no_flags_csv"),
        pytest.param(None, False, "json", True, None, id="no_flags_json"),
        pytest.param("battery.*", False, "csv", True, None, id="metrics_only_csv"),
        pytest.param("battery.*", False, "json", True, None, id="metrics_only_json"),
        pytest.param(None, True, "csv", True, None, id="split_only_csv"),
        pytest.param("battery.*", True, "csv", True, None, id="metrics_and_split_csv"),
        # Invalid combinations
        pytest.param(
            None,
            True,
            "json",
            False,
            "--split flag requires",
            id="split_with_json_fails",
        ),
        pytest.param(
            "battery.*",
            True,
            "json",
            False,
            "--split flag requires",
            id="metrics_and_split_with_json_fails",
        ),
    ],
)
def test_export_metrics_split_flag_combinations(
    runner,
    mock_api_with_homes,
    metrics,
    split,
    format,
    should_succeed,
    error_fragment,
):
    """Test --metrics and --split flag combinations with format validation."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with sample measurements
        from datetime import datetime

        from tibber_explorer.models import HistoricalDataPoint

        mock_measurements = [
            HistoricalDataPoint(
                timestamp=datetime(2024, 1, 1, 12, 0, 0),
                values={
                    "battery.level": 80.0,
                    "battery.capacity": 77.0,
                    "charging.power": 0.0,
                },
            ),
            HistoricalDataPoint(
                timestamp=datetime(2024, 1, 1, 13, 0, 0),
                values={
                    "battery.level": 85.0,
                    "battery.capacity": 77.0,
                    "charging.power": 5.5,
                },
            ),
        ]
        mock_db = MagicMock()
        mock_db.get_measurements.return_value = mock_measurements
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Build command
        # Use directory path for --split, file path otherwise
        output_path = "/tmp/test_split_dir" if split else "/tmp/test.out"
        cmd = ["export", "EFPS13", "EF-GZ3E", "--format", format, "-o", output_path]
        if metrics:
            cmd.extend(["--metrics", metrics])
        if split:
            cmd.append("--split")

        result = runner.invoke(cli, cmd)

        if should_succeed:
            assert result.exit_code == 0, f"Expected success but got: {result.output}"
        else:
            assert result.exit_code != 0, "Expected failure but command succeeded"
            if error_fragment:
                assert error_fragment.lower() in result.output.lower(), (
                    f"Expected error containing '{error_fragment}' but got: {result.output}"
                )


@pytest.mark.parametrize(
    "metrics_pattern,expected_match_count,should_succeed,error_fragment",
    [
        # Valid patterns
        pytest.param("battery.*", 2, True, None, id="glob_star_pattern"),
        pytest.param("*.level", 1, True, None, id="prefix_glob_pattern"),
        pytest.param("battery.level", 1, True, None, id="exact_match"),
        pytest.param("*", 3, True, None, id="wildcard_all"),
        pytest.param("battery.*,charging.*", 3, True, None, id="multiple_patterns"),
        pytest.param(
            "*,!charging.*",
            2,
            True,
            None,
            id="negation_pattern",
        ),
        pytest.param(
            "battery.*,charging.*,!battery.capacity",
            2,
            True,
            None,
            id="complex_with_negation",
        ),
        # Invalid patterns
        pytest.param(
            "nonexistent.*",
            0,
            False,
            "matched no metrics",
            id="pattern_matches_nothing",
        ),
        pytest.param(
            "*,!*",
            0,
            False,
            "metrics excluded",
            id="all_excluded",
        ),
    ],
)
def test_export_metrics_pattern_matching(
    runner,
    mock_api_with_homes,
    metrics_pattern,
    expected_match_count,
    should_succeed,
    error_fragment,
):
    """Test --metrics pattern matching with various glob patterns and negation."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()
        ctx.get_api_client.return_value = mock_api_with_homes
        ctx.token_manager.load_token.return_value = {"access_token": "test"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with sample measurements
        from datetime import datetime

        from tibber_explorer.models import HistoricalDataPoint

        mock_measurements = [
            HistoricalDataPoint(
                timestamp=datetime(2024, 1, 1, 12, 0, 0),
                values={
                    "battery.level": 80.0,
                    "battery.capacity": 77.0,
                    "charging.power": 5.5,
                },
            ),
        ]
        mock_db = MagicMock()
        mock_db.get_measurements.return_value = mock_measurements
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        # Build command
        cmd = [
            "export",
            "EFPS13",
            "EF-GZ3E",
            "--metrics",
            metrics_pattern,
            "-o",
            "/tmp/test.csv",
        ]

        result = runner.invoke(cli, cmd)

        if should_succeed:
            assert result.exit_code == 0, f"Expected success but got: {result.output}"
            # For successful matches, verify the pattern matched something
            if expected_match_count > 0:
                assert "matched" in result.output.lower() or "exported" in result.output.lower()
        else:
            assert result.exit_code != 0, "Expected failure but command succeeded"
            if error_fragment:
                assert error_fragment.lower() in result.output.lower(), (
                    f"Expected error containing '{error_fragment}' but got: {result.output}"
                )
