"""Tests for data visualization and export functionality."""

import json
from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest

from tests.conftest import create_test_device
from tibber_explorer.models import HistoricalDataPoint
from tibber_explorer.visualization import (
    MeasurementExporter,
    Visualizer,
    calculate_statistics,
)


@pytest.fixture
def sample_measurements():
    """Create sample measurements for testing."""
    base_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    return [
        HistoricalDataPoint(
            timestamp=base_time,
            values={"temperature": 20.0, "humidity": 50.0},
        ),
        HistoricalDataPoint(
            timestamp=base_time + timedelta(hours=1),
            values={"temperature": 22.0, "humidity": 55.0},
        ),
        HistoricalDataPoint(
            timestamp=base_time + timedelta(hours=2),
            values={"temperature": 21.0, "humidity": 52.0},
        ),
        HistoricalDataPoint(
            timestamp=base_time + timedelta(hours=3),
            values={"temperature": 23.0, "humidity": 58.0},
        ),
    ]


@pytest.fixture
def sample_device():
    """Create a sample device for testing."""
    return create_test_device(
        device_id="device-123",
        name="Living Room Sensor",
        brand="TestBrand",
        model="Model-1",
    )


# Statistics Tests


def test_calculate_statistics_computes_min_max_avg(sample_measurements):
    """Calculate statistics computes min, max, and average correctly."""
    stats = calculate_statistics(sample_measurements, "temperature")

    assert stats.metric_name == "temperature"
    assert stats.count == 4
    assert stats.min_value == 20.0
    assert stats.max_value == 23.0
    assert stats.avg_value == 21.5  # (20 + 22 + 21 + 23) / 4
    assert stats.first_timestamp == datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert stats.last_timestamp == datetime(2025, 1, 1, 15, 0, 0, tzinfo=UTC)


def test_calculate_statistics_handles_missing_metric(sample_measurements):
    """Calculate statistics returns None for non-existent metric."""
    stats = calculate_statistics(sample_measurements, "non_existent")

    assert stats is None


def test_calculate_statistics_handles_empty_measurements():
    """Calculate statistics handles empty measurement list."""
    stats = calculate_statistics([], "temperature")

    assert stats is None


def test_calculate_statistics_computes_median(sample_measurements):
    """Calculate statistics computes median correctly."""
    stats = calculate_statistics(sample_measurements, "temperature")

    # Values: [20.0, 22.0, 21.0, 23.0]
    # Sorted: [20.0, 21.0, 22.0, 23.0]
    # Median: (21.0 + 22.0) / 2 = 21.5
    assert stats.median_value == 21.5


def test_calculate_statistics_with_odd_number_of_values():
    """Calculate statistics computes median with odd number of values."""
    measurements = [
        HistoricalDataPoint(
            timestamp=datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC),
            values={"temperature": 20.0},
        ),
        HistoricalDataPoint(
            timestamp=datetime(2025, 1, 1, 13, 0, 0, tzinfo=UTC),
            values={"temperature": 25.0},
        ),
        HistoricalDataPoint(
            timestamp=datetime(2025, 1, 1, 14, 0, 0, tzinfo=UTC),
            values={"temperature": 30.0},
        ),
    ]

    stats = calculate_statistics(measurements, "temperature")

    # Median of [20.0, 25.0, 30.0] is 25.0
    assert stats.median_value == 25.0


# CSV Export Tests


def test_export_to_csv_creates_valid_csv(sample_measurements, sample_device):
    """Export to CSV creates valid CSV format."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_csv(
        measurements=sample_measurements,
        device=sample_device,
        output=output,
    )

    csv_content = output.getvalue()

    # Check CSV headers
    assert "timestamp,device_id,device_name,metric,value" in csv_content

    # Check device info is included
    assert "device-123" in csv_content
    assert "Living Room Sensor" in csv_content

    # Check values are present
    assert "temperature,20.0" in csv_content
    assert "humidity,50.0" in csv_content


def test_export_to_csv_handles_empty_measurements(sample_device):
    """Export to CSV handles empty measurements."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_csv(
        measurements=[],
        device=sample_device,
        output=output,
    )

    csv_content = output.getvalue()

    # Should still have headers
    assert "timestamp,device_id,device_name,metric,value" in csv_content


def test_export_to_csv_file(sample_measurements, sample_device, tmp_path):
    """Export to CSV can write to file."""
    exporter = MeasurementExporter()
    output_file = tmp_path / "export.csv"

    exporter.export_to_csv_file(
        measurements=sample_measurements,
        device=sample_device,
        filepath=output_file,
    )

    # File should exist
    assert output_file.exists()

    # File should contain data
    content = output_file.read_text()
    assert "device-123" in content
    assert "temperature" in content


def test_export_to_csv_multiple_metrics(sample_measurements, sample_device):
    """Export to CSV handles multiple metrics per measurement."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_csv(
        measurements=sample_measurements,
        device=sample_device,
        output=output,
    )

    csv_content = output.getvalue()
    lines = csv_content.strip().split("\n")

    # Header + (4 measurements × 2 metrics) = 9 lines
    assert len(lines) == 9


# JSON Export Tests


def test_export_to_json_creates_valid_json(sample_measurements, sample_device):
    """Export to JSON creates valid JSON format."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_json(
        measurements=sample_measurements,
        device=sample_device,
        output=output,
    )

    json_content = output.getvalue()
    data = json.loads(json_content)

    # Check structure
    assert "device" in data
    assert "measurements" in data

    # Check device info
    assert data["device"]["id"] == "device-123"
    assert data["device"]["name"] == "Living Room Sensor"

    # Check measurements
    assert len(data["measurements"]) == 4
    assert data["measurements"][0]["values"]["temperature"] == 20.0


def test_export_to_json_handles_empty_measurements(sample_device):
    """Export to JSON handles empty measurements."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_json(
        measurements=[],
        device=sample_device,
        output=output,
    )

    json_content = output.getvalue()
    data = json.loads(json_content)

    assert data["device"]["id"] == "device-123"
    assert data["measurements"] == []


def test_export_to_json_file(sample_measurements, sample_device, tmp_path):
    """Export to JSON can write to file."""
    exporter = MeasurementExporter()
    output_file = tmp_path / "export.json"

    exporter.export_to_json_file(
        measurements=sample_measurements,
        device=sample_device,
        filepath=output_file,
    )

    # File should exist
    assert output_file.exists()

    # File should contain valid JSON
    data = json.loads(output_file.read_text())
    assert data["device"]["id"] == "device-123"
    assert len(data["measurements"]) == 4


def test_export_to_json_preserves_timestamp_format(sample_measurements, sample_device):
    """Export to JSON preserves ISO format timestamps."""
    exporter = MeasurementExporter()
    output = StringIO()

    exporter.export_to_json(
        measurements=sample_measurements,
        device=sample_device,
        output=output,
    )

    json_content = output.getvalue()
    data = json.loads(json_content)

    # Should be ISO format
    timestamp = data["measurements"][0]["timestamp"]
    assert "2025-01-01" in timestamp
    assert "T" in timestamp  # ISO format separator


# Visualization Tests


def test_visualizer_creates_time_series_plot(sample_measurements, sample_device):
    """Visualizer creates time-series plot."""
    visualizer = Visualizer()

    fig = visualizer.create_time_series_plot(
        measurements=sample_measurements,
        device=sample_device,
        metric="temperature",
    )

    # Should return a plotly figure
    assert fig is not None
    assert hasattr(fig, "data")
    assert hasattr(fig, "layout")

    # Should have data points
    assert len(fig.data) > 0

    # Should have title
    assert "temperature" in fig.layout.title.text.lower()
    assert "Living Room Sensor" in fig.layout.title.text


def test_visualizer_handles_missing_metric(sample_measurements, sample_device):
    """Visualizer handles missing metric gracefully."""
    visualizer = Visualizer()

    fig = visualizer.create_time_series_plot(
        measurements=sample_measurements,
        device=sample_device,
        metric="non_existent",
    )

    # Should still create figure but with no data
    assert fig is not None
    assert len(fig.data) == 0


def test_visualizer_creates_multi_metric_plot(sample_measurements, sample_device):
    """Visualizer creates plot with multiple metrics."""
    visualizer = Visualizer()

    fig = visualizer.create_multi_metric_plot(
        measurements=sample_measurements,
        device=sample_device,
        metrics=["temperature", "humidity"],
    )

    # Should have two traces (one per metric)
    assert len(fig.data) == 2

    # Check trace names
    trace_names = [trace.name for trace in fig.data]
    assert "temperature" in trace_names
    assert "humidity" in trace_names


def test_visualizer_creates_comparison_plot(sample_measurements, sample_device):
    """Visualizer creates comparison plot for multiple devices."""
    device2 = create_test_device(
        device_id="device-456",
        name="Bedroom Sensor",
        brand="TestBrand",
        model="Model-1",
    )

    visualizer = Visualizer()

    fig = visualizer.create_comparison_plot(
        device_measurements=[
            (sample_device, sample_measurements),
            (device2, sample_measurements),  # Same measurements for testing
        ],
        metric="temperature",
    )

    # Should have two traces (one per device)
    assert len(fig.data) == 2

    # Check trace names include device names
    trace_names = [trace.name for trace in fig.data]
    assert any("Living Room Sensor" in name for name in trace_names)
    assert any("Bedroom Sensor" in name for name in trace_names)


def test_visualizer_saves_plot_to_file(sample_measurements, sample_device, tmp_path):
    """Visualizer can save plot to HTML file."""
    visualizer = Visualizer()
    output_file = tmp_path / "plot.html"

    fig = visualizer.create_time_series_plot(
        measurements=sample_measurements,
        device=sample_device,
        metric="temperature",
    )

    visualizer.save_plot(fig, output_file)

    # File should exist
    assert output_file.exists()

    # File should be HTML
    content = output_file.read_text()
    assert "<html>" in content or "<!DOCTYPE html>" in content
    assert "plotly" in content.lower()


def test_visualizer_creates_statistics_summary(sample_measurements, sample_device):
    """Visualizer creates statistics summary table."""
    visualizer = Visualizer()

    fig = visualizer.create_statistics_table(
        measurements=sample_measurements,
        device=sample_device,
        metrics=["temperature", "humidity"],
    )

    # Should return a plotly table figure
    assert fig is not None
    assert len(fig.data) > 0

    # Should be a table type
    assert fig.data[0].type == "table"
