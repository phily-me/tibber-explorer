"""Integration tests for file export operations with real filesystem I/O.

These tests use real file writes to validate:
- CSV export format and parseability
- JSON export structure and validity
- HTML visualization output
- File permissions and error handling
"""

import csv
import json

from tibber_explorer.visualization import MeasurementExporter, Visualizer


def test_csv_export_creates_valid_file(populated_db, sample_device, integration_output_dir):
    """Test that CSV export creates a valid parseable CSV file."""
    output_file = integration_output_dir / "export.csv"

    # Get measurements from database
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    # Export to CSV
    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, sample_device, output_file)

    # Verify file exists
    assert output_file.exists()

    # Parse CSV and validate structure
    with open(output_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Should have rows (72 measurements × 4 metrics = 288 rows)
    assert len(rows) == 288

    # Validate CSV structure
    assert "timestamp" in rows[0]
    assert "device_id" in rows[0]
    assert "device_name" in rows[0]
    assert "metric" in rows[0]
    assert "value" in rows[0]

    # Validate data
    assert rows[0]["device_id"] == sample_device.id
    assert rows[0]["device_name"] == sample_device.info.name


def test_json_export_creates_valid_file(populated_db, sample_device, integration_output_dir):
    """Test that JSON export creates a valid JSON file."""
    output_file = integration_output_dir / "export.json"

    # Get measurements from database
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    # Export to JSON
    exporter = MeasurementExporter()
    exporter.export_to_json_file(measurements, sample_device, output_file)

    # Verify file exists
    assert output_file.exists()

    # Parse JSON and validate structure
    with open(output_file) as f:
        data = json.load(f)

    # Validate JSON structure
    assert "device" in data
    assert data["device"]["id"] == sample_device.id
    assert data["device"]["name"] == sample_device.info.name
    assert "measurements" in data
    assert isinstance(data["measurements"], list)
    assert len(data["measurements"]) == 72


def test_csv_export_handles_special_characters(integration_db, sample_home, integration_output_dir):
    """Test that CSV export properly escapes special characters."""
    from datetime import datetime

    from tibber_explorer.models import Device, DeviceInfo, HistoricalDataPoint, SupportedHistory

    # Setup: create device with special characters in name
    integration_db.save_home(sample_home)

    special_device = Device(
        id="device-special",
        info=DeviceInfo(
            name='Device with "quotes" and, commas',
            brand="Test Brand",
            model="Test Model"
        ),
        supported_history=SupportedHistory(resolutions=["HOURLY"])
    )
    integration_db.save_device(sample_home.id, special_device)

    # Add measurement
    measurement = HistoricalDataPoint(
        timestamp=datetime(2024, 1, 1, 12, 0, 0),
        values={"temperature": 20.0}
    )
    integration_db.save_measurements(special_device.id, [measurement])

    # Export to CSV
    output_file = integration_output_dir / "special_chars.csv"
    measurements = integration_db.get_measurements(device_id=special_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, special_device, output_file)

    # Parse CSV - should handle special characters correctly
    with open(output_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 1
    assert rows[0]["device_name"] == 'Device with "quotes" and, commas'


def test_json_export_handles_unicode(integration_db, sample_home, integration_output_dir):
    """Test that JSON export properly handles unicode characters."""
    from datetime import datetime

    from tibber_explorer.models import Device, DeviceInfo, HistoricalDataPoint, SupportedHistory

    # Setup: create device with unicode in name
    integration_db.save_home(sample_home)

    unicode_device = Device(
        id="device-unicode",
        info=DeviceInfo(
            name="Température Sensor 温度",
            brand="Test Brand",
            model="Test Model"
        ),
        supported_history=SupportedHistory(resolutions=["HOURLY"])
    )
    integration_db.save_device(sample_home.id, unicode_device)

    # Add measurement
    measurement = HistoricalDataPoint(
        timestamp=datetime(2024, 1, 1, 12, 0, 0),
        values={"temperature": 20.0}
    )
    integration_db.save_measurements(unicode_device.id, [measurement])

    # Export to JSON
    output_file = integration_output_dir / "unicode.json"
    measurements = integration_db.get_measurements(device_id=unicode_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_json_file(measurements, unicode_device, output_file)

    # Parse JSON - should handle unicode correctly
    with open(output_file, encoding="utf-8") as f:
        data = json.load(f)

    assert data["device"]["name"] == "Température Sensor 温度"


def test_html_visualization_creates_file(populated_db, sample_device, integration_output_dir):
    """Test that HTML visualization creates a valid HTML file."""
    output_file = integration_output_dir / "plot.html"

    # Get measurements from database
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    # Create visualization
    visualizer = Visualizer()
    fig = visualizer.create_time_series_plot(measurements, sample_device, "temperature")
    visualizer.save_plot(fig, output_file)

    # Verify file exists
    assert output_file.exists()

    # Verify it's HTML
    content = output_file.read_text()
    assert "<!DOCTYPE html>" in content or "<html>" in content.lower()
    assert "plotly" in content.lower()


def test_multiple_exports_to_same_directory(populated_db, sample_device, integration_output_dir):
    """Test that multiple exports can coexist in same directory."""
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    # Export to multiple formats
    csv_file = integration_output_dir / "data.csv"
    json_file = integration_output_dir / "data.json"
    html_file = integration_output_dir / "plot.html"

    exporter = MeasurementExporter()
    visualizer = Visualizer()

    exporter.export_to_csv_file(measurements, sample_device, csv_file)
    exporter.export_to_json_file(measurements, sample_device, json_file)

    fig = visualizer.create_time_series_plot(measurements, sample_device, "temperature")
    visualizer.save_plot(fig, html_file)

    # All files should exist
    assert csv_file.exists()
    assert json_file.exists()
    assert html_file.exists()


def test_export_overwrites_existing_file(populated_db, sample_device, integration_output_dir):
    """Test that export overwrites existing files."""
    output_file = integration_output_dir / "overwrite_test.csv"

    # Create initial file with dummy content
    output_file.write_text("dummy content")
    initial_size = output_file.stat().st_size

    # Export should overwrite
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, sample_device, output_file)

    # File should be overwritten (different size)
    new_size = output_file.stat().st_size
    assert new_size != initial_size

    # Should be valid CSV
    with open(output_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) > 0


def test_csv_export_preserves_timestamp_format(populated_db, sample_device, integration_output_dir):
    """Test that CSV export preserves ISO 8601 timestamp format."""
    output_file = integration_output_dir / "timestamps.csv"

    measurements = populated_db.get_measurements(device_id=sample_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, sample_device, output_file)

    # Parse CSV and check timestamp format
    with open(output_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Check first timestamp is ISO 8601 format
    timestamp_str = rows[0]["timestamp"]
    assert "T" in timestamp_str  # ISO format has T separator
    assert len(timestamp_str) >= 19  # YYYY-MM-DDTHH:MM:SS minimum


def test_json_export_numeric_values(populated_db, sample_device, integration_output_dir):
    """Test that JSON export preserves numeric types."""
    output_file = integration_output_dir / "numeric.json"

    measurements = populated_db.get_measurements(device_id=sample_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_json_file(measurements, sample_device, output_file)

    # Parse JSON and validate numeric types
    with open(output_file) as f:
        data = json.load(f)

    # Check that values are numbers, not strings
    first_measurement = data["measurements"][0]
    for key, value in first_measurement["values"].items():
        assert isinstance(value, (int, float)), f"Value for {key} should be numeric, got {type(value)}"


def test_export_to_nested_directory(populated_db, sample_device, integration_output_dir):
    """Test exporting to nested directory structure."""
    nested_dir = integration_output_dir / "exports" / "2024" / "january"
    nested_dir.mkdir(parents=True, exist_ok=True)

    output_file = nested_dir / "export.csv"

    measurements = populated_db.get_measurements(device_id=sample_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, sample_device, output_file)

    assert output_file.exists()
    assert output_file.parent == nested_dir


def test_csv_export_empty_measurements(sample_device, integration_output_dir):
    """Test CSV export with empty measurements list."""
    output_file = integration_output_dir / "empty.csv"

    # Export empty list
    exporter = MeasurementExporter()
    exporter.export_to_csv_file([], sample_device, output_file)

    # File should exist with headers only
    assert output_file.exists()

    with open(output_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 0  # No data rows


def test_json_export_empty_measurements(sample_device, integration_output_dir):
    """Test JSON export with empty measurements list."""
    output_file = integration_output_dir / "empty.json"

    # Export empty list
    exporter = MeasurementExporter()
    exporter.export_to_json_file([], sample_device, output_file)

    # File should exist with valid JSON structure
    assert output_file.exists()

    with open(output_file) as f:
        data = json.load(f)

    assert "device" in data
    assert "measurements" in data
    assert len(data["measurements"]) == 0


def test_file_permissions_after_export(populated_db, sample_device, integration_output_dir):
    """Test that exported files have appropriate permissions."""
    output_file = integration_output_dir / "permissions_test.csv"

    measurements = populated_db.get_measurements(device_id=sample_device.id)

    exporter = MeasurementExporter()
    exporter.export_to_csv_file(measurements, sample_device, output_file)

    # File should be readable
    assert output_file.exists()
    assert output_file.is_file()

    # Should be able to read the file
    content = output_file.read_text()
    assert len(content) > 0
