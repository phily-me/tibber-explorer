"""Data visualization and export utilities for Tibber device measurements."""

import csv
import json
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

import plotly.graph_objects as go

from tibber_explorer.models import Device, HistoricalDataPoint


@dataclass
class MeasurementStats:
    """Statistics for a measurement metric.

    Attributes:
        metric_name: Name of the metric
        count: Number of data points
        min_value: Minimum value
        max_value: Maximum value
        avg_value: Average value
        median_value: Median value
        first_timestamp: Timestamp of first measurement
        last_timestamp: Timestamp of last measurement
    """

    metric_name: str
    count: int
    min_value: float
    max_value: float
    avg_value: float
    median_value: float
    first_timestamp: datetime
    last_timestamp: datetime


def calculate_statistics(
    measurements: list[HistoricalDataPoint],
    metric: str,
) -> MeasurementStats | None:
    """Calculate statistics for a specific metric.

    Args:
        measurements: List of historical data points
        metric: Name of the metric to analyze

    Returns:
        Statistics object or None if metric not found or no data
    """
    if not measurements:
        return None

    # Extract values for the metric
    values = []
    for measurement in measurements:
        if metric in measurement.values:
            value = measurement.values[metric]
            if isinstance(value, (int, float)):
                values.append(float(value))

    if not values:
        return None

    return MeasurementStats(
        metric_name=metric,
        count=len(values),
        min_value=min(values),
        max_value=max(values),
        avg_value=statistics.mean(values),
        median_value=statistics.median(values),
        first_timestamp=measurements[0].timestamp,
        last_timestamp=measurements[-1].timestamp,
    )


class MeasurementExporter:
    """Export device measurements to various formats."""

    def export_to_csv(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        output: TextIO,
    ) -> None:
        """Export measurements to CSV format.

        Exports in long format with columns:
        timestamp, device_id, device_name, metric, value

        Args:
            measurements: List of historical data points
            device: Device information
            output: Output stream (file or StringIO)
        """
        writer = csv.writer(output)

        # Write header
        writer.writerow(["timestamp", "device_id", "device_name", "metric", "value"])

        # Write data rows
        for measurement in measurements:
            for metric, value in measurement.values.items():
                writer.writerow(
                    [
                        measurement.timestamp.isoformat(),
                        device.id,
                        device.name,
                        metric,
                        value,
                    ]
                )

    def export_to_csv_file(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        filepath: Path,
    ) -> None:
        """Export measurements to CSV file.

        Args:
            measurements: List of historical data points
            device: Device information
            filepath: Output file path
        """
        with open(filepath, "w", newline="") as f:
            self.export_to_csv(measurements, device, f)

    def export_to_json(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        output: TextIO,
    ) -> None:
        """Export measurements to JSON format.

        Args:
            measurements: List of historical data points
            device: Device information
            output: Output stream (file or StringIO)
        """
        data = {
            "device": {
                "id": device.id,
                "name": device.name,
                "brand": device.brand,
                "model": device.model,
            },
            "measurements": [
                {
                    "timestamp": m.timestamp.isoformat(),
                    "values": m.values,
                }
                for m in measurements
            ],
        }

        json.dump(data, output, indent=2)

    def export_to_json_file(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        filepath: Path,
    ) -> None:
        """Export measurements to JSON file.

        Args:
            measurements: List of historical data points
            device: Device information
            filepath: Output file path
        """
        with open(filepath, "w") as f:
            self.export_to_json(measurements, device, f)


class Visualizer:
    """Create interactive visualizations of device measurements."""

    def create_time_series_plot(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        metric: str,
    ) -> go.Figure:
        """Create time-series plot for a single metric.

        Args:
            measurements: List of historical data points
            device: Device information
            metric: Metric to plot

        Returns:
            Plotly figure object
        """
        # Extract timestamps and values
        timestamps = []
        values = []

        for measurement in measurements:
            if metric in measurement.values:
                timestamps.append(measurement.timestamp)
                values.append(measurement.values[metric])

        # Create figure
        fig = go.Figure()

        # Only add trace if data exists
        if timestamps:
            fig.add_trace(
                go.Scatter(
                    x=timestamps,
                    y=values,
                    mode="lines+markers",
                    name=metric,
                    line=dict(width=2),
                    marker=dict(size=6),
                )
            )

        # Update layout
        fig.update_layout(
            title=f"{metric.title()} - {device.name}",
            xaxis_title="Time",
            yaxis_title=metric.title(),
            hovermode="x unified",
            template="plotly_white",
        )

        return fig

    def create_multi_metric_plot(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        metrics: list[str],
    ) -> go.Figure:
        """Create time-series plot with multiple metrics.

        Args:
            measurements: List of historical data points
            device: Device information
            metrics: List of metrics to plot

        Returns:
            Plotly figure object
        """
        fig = go.Figure()

        for metric in metrics:
            # Extract timestamps and values for this metric
            timestamps = []
            values = []

            for measurement in measurements:
                if metric in measurement.values:
                    timestamps.append(measurement.timestamp)
                    values.append(measurement.values[metric])

            if timestamps:  # Only add if data exists
                fig.add_trace(
                    go.Scatter(
                        x=timestamps,
                        y=values,
                        mode="lines+markers",
                        name=metric,
                        line=dict(width=2),
                        marker=dict(size=6),
                    )
                )

        # Update layout
        fig.update_layout(
            title=f"Measurements - {device.name}",
            xaxis_title="Time",
            yaxis_title="Value",
            hovermode="x unified",
            template="plotly_white",
        )

        return fig

    def create_comparison_plot(
        self,
        device_measurements: list[tuple[Device, list[HistoricalDataPoint]]],
        metric: str,
    ) -> go.Figure:
        """Create comparison plot for multiple devices.

        Args:
            device_measurements: List of (device, measurements) tuples
            metric: Metric to compare

        Returns:
            Plotly figure object
        """
        fig = go.Figure()

        for device, measurements in device_measurements:
            # Extract timestamps and values for this device
            timestamps = []
            values = []

            for measurement in measurements:
                if metric in measurement.values:
                    timestamps.append(measurement.timestamp)
                    values.append(measurement.values[metric])

            if timestamps:  # Only add if data exists
                fig.add_trace(
                    go.Scatter(
                        x=timestamps,
                        y=values,
                        mode="lines+markers",
                        name=f"{device.name} - {metric}",
                        line=dict(width=2),
                        marker=dict(size=6),
                    )
                )

        # Update layout
        fig.update_layout(
            title=f"{metric.title()} Comparison",
            xaxis_title="Time",
            yaxis_title=metric.title(),
            hovermode="x unified",
            template="plotly_white",
        )

        return fig

    def create_statistics_table(
        self,
        measurements: list[HistoricalDataPoint],
        device: Device,
        metrics: list[str],
    ) -> go.Figure:
        """Create statistics summary table.

        Args:
            measurements: List of historical data points
            device: Device information
            metrics: List of metrics to analyze

        Returns:
            Plotly table figure
        """
        # Calculate statistics for each metric
        stats_list = []
        for metric in metrics:
            stats = calculate_statistics(measurements, metric)
            if stats:
                stats_list.append(stats)

        # Prepare table data
        headers = ["Metric", "Count", "Min", "Max", "Average", "Median"]
        rows = [
            [
                stats.metric_name,
                str(stats.count),
                f"{stats.min_value:.2f}",
                f"{stats.max_value:.2f}",
                f"{stats.avg_value:.2f}",
                f"{stats.median_value:.2f}",
            ]
            for stats in stats_list
        ]

        # Transpose for table format
        cells = list(zip(*rows)) if rows else [[] for _ in headers]

        fig = go.Figure(
            data=[
                go.Table(
                    header=dict(
                        values=headers,
                        fill_color="paleturquoise",
                        align="left",
                        font=dict(size=12, color="black"),
                    ),
                    cells=dict(
                        values=cells,
                        fill_color="lavender",
                        align="left",
                        font=dict(size=11),
                    ),
                )
            ]
        )

        fig.update_layout(
            title=f"Statistics Summary - {device.name}",
        )

        return fig

    def save_plot(self, fig: go.Figure, filepath: Path) -> None:
        """Save plot to HTML file.

        Args:
            fig: Plotly figure object
            filepath: Output file path
        """
        fig.write_html(str(filepath))
