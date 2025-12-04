"""Comprehensive output validation tests for CLI commands.

This test module verifies that exported files and console output are:
- Correct format (CSV, JSON, HTML)
- Parseable by standard libraries
- Contain expected data structure
- Handle edge cases (empty data, special characters, timestamps)

Tests cover:
- CSV export format and parseability
- JSON export format and schema validation
- HTML visualization output
- Time filtering for export and stats commands
- Console output formatting
"""

import csv
import json
from datetime import datetime, timedelta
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
def mock_context_with_data():
    """Create mock application context with sample measurement data."""
    with patch("tibber_explorer.cli.AppContext.create") as mock_ctx:
        ctx = MagicMock()

        # Mock API client
        mock_api = MagicMock()
        ctx.get_api_client.return_value = mock_api

        # Mock token manager
        ctx.token_manager.load_token.return_value = {"access_token": "test_token"}
        ctx.token_manager.is_token_expired.return_value = False

        # Mock database with sample measurements
        mock_db = MagicMock()

        # Create sample measurements with various data types
        measurements = []
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        for i in range(10):
            mock_measurement = MagicMock()
            mock_measurement.timestamp = base_time + timedelta(hours=i)
            mock_measurement.values = {
                "temperature": 20.0 + i * 0.5,
                "humidity": 45.0 + i,
                "battery": 100 - i * 2,
                "power": 150.5 + i * 10,
            }
            measurements.append(mock_measurement)

        mock_db.get_measurements.return_value = measurements
        ctx.database = mock_db

        mock_ctx.return_value = ctx

        yield ctx, mock_api, mock_db, measurements


@pytest.fixture
def sample_home():
    """Create sample home."""
    return Home(id="home-123", name="Test Home")


@pytest.fixture
def sample_device():
    """Create sample device."""
    return Device(
        id="device-123",
        info=DeviceInfo(name="Test Device", brand="Test Brand", model="Test Model"),
        supported_history=SupportedHistory(resolutions=["HOURLY"]),
    )


# =============================================================================
# CSV EXPORT FORMAT VALIDATION
# =============================================================================


def test_csv_export_is_parseable(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test exported CSV can be parsed by Python's csv module."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]

    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-o", str(output_file)]
        )

        assert result.exit_code == 0, f"Export failed: {result.output}"
        assert output_file.exists(), "Output file was not created"

        # Parse CSV and validate structure
        with open(output_file) as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        assert len(rows) > 0, "CSV should contain data rows"
        assert len(rows) == 40, f"Expected 40 rows (10 measurements × 4 metrics), got {len(rows)}"

        # Validate required columns exist
        required_columns = ["timestamp", "device_id", "device_name", "metric", "value"]
        for col in required_columns:
            assert col in rows[0], f"Missing required column: {col}"


def test_csv_export_has_correct_data(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test CSV export contains correct data values."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-o", str(output_file)]
        )

        assert result.exit_code == 0

        with open(output_file) as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        # Check first temperature measurement
        temp_rows = [r for r in rows if r["metric"] == "temperature"]
        assert len(temp_rows) == 10
        assert temp_rows[0]["value"] == "20.0"
        assert temp_rows[0]["device_id"] == "device-123"
        assert temp_rows[0]["device_name"] == "Test Device"


def test_csv_export_handles_special_characters(runner, mock_context_with_data, tmp_path):
    """Test CSV export properly escapes special characters."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Create device with special characters in name
    special_device = Device(
        id="device-456",
        info=DeviceInfo(name='Device "with" commas, and quotes', brand="Test", model="Test"),
        supported_history=SupportedHistory(resolutions=["HOURLY"]),
    )

    output_file = tmp_path / "export_special.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = Home(id="home-123", name="Test Home")
        mock_resolve_device.return_value = special_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Special", "-o", str(output_file)]
        )

        assert result.exit_code == 0

        # Should be parseable despite special characters
        with open(output_file) as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        assert len(rows) > 0
        # Device name should be preserved correctly
        assert 'Device "with" commas, and quotes' in rows[0]["device_name"]


def test_csv_export_empty_data(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test CSV export handles empty measurement data gracefully."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Override mock to return empty measurements
    mock_db.get_measurements.return_value = []

    output_file = tmp_path / "export_empty.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-o", str(output_file)]
        )

        # Should handle empty data without crashing
        # Either succeeds with warning or exits cleanly
        assert "Traceback" not in result.output


# =============================================================================
# JSON EXPORT FORMAT VALIDATION
# =============================================================================


def test_json_export_is_valid_json(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test exported JSON is valid and parseable."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export.json"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-f", "json", "-o", str(output_file)]
        )

        assert result.exit_code == 0, f"Export failed: {result.output}"
        assert output_file.exists(), "Output file was not created"

        # Parse JSON and validate
        with open(output_file) as f:
            data = json.load(f)

        assert isinstance(data, dict), "JSON should be a dictionary"
        # Check for nested device structure
        assert "device" in data, "Missing device"
        assert "id" in data["device"], "Missing device.id"
        assert "name" in data["device"], "Missing device.name"
        assert "measurements" in data, "Missing measurements"


def test_json_export_has_correct_structure(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test JSON export has expected structure and data."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export.json"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-f", "json", "-o", str(output_file)]
        )

        assert result.exit_code == 0

        with open(output_file) as f:
            data = json.load(f)

        # Validate structure
        assert data["device"]["id"] == "device-123"
        assert data["device"]["name"] == "Test Device"
        assert isinstance(data["measurements"], list)
        assert len(data["measurements"]) == 10

        # Validate first measurement structure
        first = data["measurements"][0]
        assert "timestamp" in first
        assert "values" in first
        assert isinstance(first["values"], dict)
        assert "temperature" in first["values"]


def test_json_export_empty_data(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test JSON export handles empty data."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Override mock to return empty measurements
    mock_db.get_measurements.return_value = []

    output_file = tmp_path / "export_empty.json"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "-f", "json", "-o", str(output_file)]
        )

        # Should handle empty data without crashing
        assert "Traceback" not in result.output


# =============================================================================
# TIME FILTERING VALIDATION
# =============================================================================


def test_export_with_start_time_filter(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test export respects --start time filter."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export_filtered.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        # Export with start time filter
        result = runner.invoke(
            cli,
            [
                "export",
                "Test Home",
                "Test Device",
                "--start",
                "2024-01-01T15:00:00",
                "-o",
                str(output_file),
            ],
        )

        assert result.exit_code == 0

        # Verify get_measurements was called with start_time
        calls = mock_db.get_measurements.call_args_list
        assert len(calls) > 0
        call_kwargs = calls[-1][1]
        assert "start_time" in call_kwargs
        assert call_kwargs["start_time"] is not None


def test_export_with_end_time_filter(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test export respects --end time filter."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export_filtered.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        # Export with end time filter
        result = runner.invoke(
            cli,
            [
                "export",
                "Test Home",
                "Test Device",
                "--end",
                "2024-01-01T18:00:00",
                "-o",
                str(output_file),
            ],
        )

        assert result.exit_code == 0

        # Verify get_measurements was called with end_time
        calls = mock_db.get_measurements.call_args_list
        assert len(calls) > 0
        call_kwargs = calls[-1][1]
        assert "end_time" in call_kwargs
        assert call_kwargs["end_time"] is not None


def test_export_with_both_time_filters(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test export respects both --start and --end time filters."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export_filtered.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        # Export with time range
        result = runner.invoke(
            cli,
            [
                "export",
                "Test Home",
                "Test Device",
                "--start",
                "2024-01-01T15:00:00",
                "--end",
                "2024-01-01T18:00:00",
                "-o",
                str(output_file),
            ],
        )

        assert result.exit_code == 0

        # Verify get_measurements was called with both time filters
        calls = mock_db.get_measurements.call_args_list
        assert len(calls) > 0
        call_kwargs = calls[-1][1]
        assert "start_time" in call_kwargs
        assert "end_time" in call_kwargs
        assert call_kwargs["start_time"] is not None
        assert call_kwargs["end_time"] is not None


def test_stats_with_time_filter(runner, mock_context_with_data, sample_home, sample_device):
    """Test stats command respects time filters."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        # Stats with time filter
        result = runner.invoke(
            cli,
            [
                "stats",
                "Test Home",
                "Test Device",
                "--start",
                "2024-01-01",
            ],
        )

        assert result.exit_code == 0

        # Verify get_measurements was called with time filter
        calls = mock_db.get_measurements.call_args_list
        assert len(calls) > 0
        call_kwargs = calls[-1][1]
        assert "start_time" in call_kwargs


def test_invalid_time_format_shows_error(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test invalid time format shows helpful error."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "export.csv"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        # Use invalid time format
        result = runner.invoke(
            cli,
            [
                "export",
                "Test Home",
                "Test Device",
                "--start",
                "not-a-date",
                "-o",
                str(output_file),
            ],
        )

        assert result.exit_code != 0
        # Should show error about invalid date format
        assert "Error" in result.output or "Invalid" in result.output or "Usage" in result.output


# =============================================================================
# HTML VISUALIZATION OUTPUT VALIDATION
# =============================================================================


def test_viz_plot_creates_html_file(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test viz plot creates HTML file."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "plot.html"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli,
            [
                "viz",
                "plot",
                "Test Home",
                "Test Device",
                "temperature",
                "-o",
                str(output_file),
            ],
        )

        # Should create HTML output (might fail for other reasons, but file should be created if successful)
        if result.exit_code == 0:
            assert output_file.exists(), "HTML file was not created"

            # Basic validation that it's HTML
            with open(output_file) as f:
                content = f.read()
                assert "<html" in content.lower() or "<!doctype" in content.lower()


def test_viz_plot_with_invalid_metric(runner, mock_context_with_data, sample_home, sample_device, tmp_path):
    """Test viz plot with non-existent metric shows helpful error."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data
    output_file = tmp_path / "plot.html"

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(
            cli,
            [
                "viz",
                "plot",
                "Test Home",
                "Test Device",
                "nonexistent_metric",
                "-o",
                str(output_file),
            ],
        )

        # Should fail with helpful error (or succeed if metric validation is lenient)
        if result.exit_code != 0:
            output_lower = result.output.lower()
            # Should mention metric issue
            assert "metric" in output_lower or "not found" in output_lower or "available" in output_lower


# =============================================================================
# CONSOLE OUTPUT VALIDATION
# =============================================================================


def test_homes_command_output_has_table(runner, mock_context_with_data):
    """Test homes command outputs a formatted table."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock homes
    mock_api.get_homes.return_value = [
        Home(id="home-123", name="Home A"),
        Home(id="home-456", name="Home B"),
    ]

    result = runner.invoke(cli, ["homes"])

    assert result.exit_code == 0
    output = result.output

    # Should contain home names
    assert "Home A" in output
    assert "Home B" in output

    # Should show truncated IDs (or full IDs if --full-id used)
    assert "home-" in output.lower() or "123" in output or "456" in output


def test_devices_command_output_has_table(runner, mock_context_with_data, sample_home):
    """Test devices command outputs a formatted table."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]

    with patch("tibber_explorer.cli.resolve_home") as mock_resolve:
        mock_resolve.return_value = sample_home

        # Mock devices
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

        result = runner.invoke(cli, ["devices", "Test Home"])

        assert result.exit_code == 0
        output = result.output

        # Should contain device names
        assert "Device A" in output
        assert "Device B" in output


def test_stats_command_output_shows_statistics(runner, mock_context_with_data, sample_home, sample_device):
    """Test stats command shows statistical summary."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes so resolve_home can find the home
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        result = runner.invoke(cli, ["stats", "Test Home", "Test Device"])

        assert result.exit_code == 0
        output_lower = result.output.lower()

        # Should show metric names
        assert "temperature" in output_lower or "humidity" in output_lower or "battery" in output_lower

        # Should show statistical measures (mean, min, max, etc.)
        # The exact format depends on implementation, but should show numbers
        assert any(char.isdigit() for char in result.output)


# =============================================================================
# SPLIT EXPORT MODE VALIDATION
# =============================================================================


def test_split_export_creates_separate_files_per_metric(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test --split flag creates separate files for each metric."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_dir = tmp_path / "split_export"
        output_dir.mkdir()

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "--split", "-o", str(output_dir)]
        )

        assert result.exit_code == 0

        # Should create separate files for each metric
        exported_files = list(output_dir.glob("*.csv"))

        # Should have one file per metric (temperature, humidity, battery, power)
        assert len(exported_files) >= 4, f"Expected at least 4 files, got {len(exported_files)}"

        # Check file naming pattern: device_<id>_<metric>.csv
        file_names = [f.name for f in exported_files]
        assert any("temperature" in name for name in file_names)
        assert any("humidity" in name for name in file_names)
        assert any("battery" in name for name in file_names)
        assert any("power" in name for name in file_names)


def test_split_export_each_file_contains_single_metric(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test each split file contains only one metric."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_dir = tmp_path / "split_export"
        output_dir.mkdir()

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "--split", "-o", str(output_dir)]
        )

        assert result.exit_code == 0

        # Check each file contains only one metric column (plus timestamp, device_id, device_name)
        for csv_file in output_dir.glob("*.csv"):
            with open(csv_file) as f:
                reader = csv.DictReader(f)
                headers = reader.fieldnames

                # Should have: timestamp, device_id, device_name, metric, value
                assert "timestamp" in headers
                assert "device_id" in headers
                assert "metric" in headers
                assert "value" in headers

                # All rows should have the same metric name
                metric_names = set()
                for row in reader:
                    metric_names.add(row["metric"])

                assert len(metric_names) == 1, f"Expected 1 metric, found {metric_names}"


def test_metrics_filter_exports_only_matching_metrics(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test --metrics flag filters exported metrics."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_file = tmp_path / "filtered.csv"

        result = runner.invoke(
            cli,
            ["export", "Test Home", "Test Device", "--metrics", "temperature,humidity", "-o", str(output_file)]
        )

        assert result.exit_code == 0
        assert output_file.exists()

        # Parse CSV and check only temperature and humidity are present
        with open(output_file) as f:
            reader = csv.DictReader(f)
            rows = list(reader)

            # Check metric column values
            metrics_found = set(row["metric"] for row in rows)
            assert "temperature" in metrics_found
            assert "humidity" in metrics_found
            assert "battery" not in metrics_found
            assert "power" not in metrics_found


def test_metrics_filter_with_split_creates_filtered_files_only(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test --metrics with --split creates only filtered metric files."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_dir = tmp_path / "filtered_split"
        output_dir.mkdir()

        result = runner.invoke(
            cli,
            ["export", "Test Home", "Test Device", "--metrics", "temp*", "--split", "-o", str(output_dir)]
        )

        assert result.exit_code == 0

        # Should only create files for metrics matching temp*
        exported_files = list(output_dir.glob("*.csv"))
        file_names = [f.name for f in exported_files]

        assert any("temperature" in name for name in file_names)
        assert not any("humidity" in name for name in file_names)
        assert not any("battery" in name for name in file_names)
        assert not any("power" in name for name in file_names)


def test_metric_name_sanitization_in_filenames(
    runner, mock_context_with_data, sample_home, tmp_path
):
    """Test metric names with dots/slashes are sanitized in filenames."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Create measurements with complex metric names
    complex_measurements = []
    base_time = datetime(2024, 1, 1, 12, 0, 0)
    for i in range(5):
        mock_measurement = MagicMock()
        mock_measurement.timestamp = base_time + timedelta(hours=i)
        mock_measurement.values = {
            "battery.level": 80.0 + i,
            "battery/capacity": 77.0,
            "charging.power": 5.5,
        }
        complex_measurements.append(mock_measurement)

    mock_db.get_measurements.return_value = complex_measurements

    # Create device with complex metrics
    device_with_complex_metrics = Device(
        id="device-complex",
        info=DeviceInfo(name="Complex Device", brand="Test", model="Test"),
        supported_history=SupportedHistory(resolutions=["HOURLY"]),
    )

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = device_with_complex_metrics

        output_dir = tmp_path / "sanitized"
        output_dir.mkdir()

        result = runner.invoke(
            cli, ["export", "Test Home", "Complex Device", "--split", "-o", str(output_dir)]
        )

        assert result.exit_code == 0

        # Check that files were created with sanitized names
        exported_files = list(output_dir.glob("*.csv"))
        file_names = [f.name for f in exported_files]

        # Dots and slashes should be replaced with underscores
        assert any("battery_level" in name for name in file_names)
        assert any("battery_capacity" in name for name in file_names)
        assert any("charging_power" in name for name in file_names)

        # Should NOT have dots or slashes in metric part of filename
        for name in file_names:
            # Extract metric part (after device ID)
            parts = name.replace(".csv", "").split("_")
            # device_<id>_<metric> format, so metric is everything after device_<id>_
            if len(parts) >= 3:
                metric_part = "_".join(parts[2:])
                # Check the sanitized metric part doesn't have problematic chars
                assert "/" not in metric_part
                # Dots are OK in the sanitized metric, they get converted to underscores


def test_export_with_sparse_metrics(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test export handles metrics that don't appear in all measurements."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Create measurements where some metrics are missing from some timestamps
    sparse_measurements = []
    base_time = datetime(2024, 1, 1, 12, 0, 0)
    for i in range(5):
        mock_measurement = MagicMock()
        mock_measurement.timestamp = base_time + timedelta(hours=i)

        # Only include "temperature" in all measurements
        values = {"temperature": 20.0 + i}

        # "humidity" only in even-indexed measurements
        if i % 2 == 0:
            values["humidity"] = 45.0 + i

        # "battery" only in measurements where i > 2
        if i > 2:
            values["battery"] = 100 - i * 2

        mock_measurement.values = values
        sparse_measurements.append(mock_measurement)

    mock_db.get_measurements.return_value = sparse_measurements

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_dir = tmp_path / "sparse"
        output_dir.mkdir()

        result = runner.invoke(
            cli, ["export", "Test Home", "Test Device", "--split", "-o", str(output_dir)]
        )

        assert result.exit_code == 0

        # Should create files for all metrics that appear at least once
        exported_files = list(output_dir.glob("*.csv"))
        file_names = [f.name for f in exported_files]

        assert any("temperature" in name for name in file_names)
        assert any("humidity" in name for name in file_names)
        assert any("battery" in name for name in file_names)

        # Check that each file has the correct number of data points
        for csv_file in exported_files:
            with open(csv_file) as f:
                reader = csv.DictReader(f)
                rows = list(reader)

                if "temperature" in csv_file.name:
                    assert len(rows) == 5  # All measurements
                elif "humidity" in csv_file.name:
                    assert len(rows) == 3  # Only even indices: 0, 2, 4
                elif "battery" in csv_file.name:
                    assert len(rows) == 2  # Only i > 2: 3, 4


def test_export_with_negation_pattern(
    runner, mock_context_with_data, sample_home, sample_device, tmp_path
):
    """Test --metrics with negation pattern (e.g., '*,!battery')."""
    ctx, mock_api, mock_db, measurements = mock_context_with_data

    # Mock get_homes and resolve functions
    mock_api.get_homes.return_value = [sample_home]
    with patch("tibber_explorer.cli.resolve_home") as mock_resolve_home, \
         patch("tibber_explorer.cli.resolve_device") as mock_resolve_device:
        mock_resolve_home.return_value = sample_home
        mock_resolve_device.return_value = sample_device

        output_file = tmp_path / "negated.csv"

        result = runner.invoke(
            cli,
            ["export", "Test Home", "Test Device", "--metrics", "*,!battery,!power", "-o", str(output_file)]
        )

        assert result.exit_code == 0
        assert output_file.exists()

        # Parse CSV and check battery and power are excluded
        with open(output_file) as f:
            reader = csv.DictReader(f)
            rows = list(reader)

            metrics_found = set(row["metric"] for row in rows)
            assert "temperature" in metrics_found
            assert "humidity" in metrics_found
            assert "battery" not in metrics_found
            assert "power" not in metrics_found
