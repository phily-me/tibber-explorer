"""Real-time display for device monitoring."""

import threading
import time
from collections import defaultdict, deque
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

from tibber_explorer.models import Device, HistoricalDataPoint


class MonitorDisplay:
    """Real-time display for device monitoring using Rich Live."""

    def __init__(self, devices: list[Device], console: Console):
        """Initialize monitor display.

        Args:
            devices: List of devices to display
            console: Rich console for output
        """
        self.devices = devices
        self.console = console

        # Thread-safe storage for latest measurements
        self._lock = threading.Lock()
        self._latest_measurements: dict[str, HistoricalDataPoint | None] = {}
        self._poll_intervals: dict[str, float] = {}
        self._last_poll_times: dict[str, datetime | None] = {}
        self._change_indicators: dict[str, bool] = {}  # True if last poll had changes

        self._running = False
        self._display_thread: threading.Thread | None = None

    def update_device_data(
        self,
        device_id: str,
        measurement: HistoricalDataPoint | None,
        interval: float,
        changed: bool,
    ) -> None:
        """Update device data (called from monitoring thread).

        Args:
            device_id: Device ID
            measurement: Latest measurement or None
            interval: Current poll interval in seconds
            changed: Whether data changed in last poll
        """
        with self._lock:
            self._latest_measurements[device_id] = measurement
            self._poll_intervals[device_id] = interval
            self._last_poll_times[device_id] = datetime.now()
            self._change_indicators[device_id] = changed

    def _create_display_layout(self) -> Layout:
        """Create the display layout.

        Returns:
            Rich Layout with header and body sections
        """
        layout = Layout()
        layout.split(
            Layout(name="header", size=3),
            Layout(name="body"),
        )
        return layout

    def _generate_header(self) -> Panel:
        """Generate header panel.

        Returns:
            Rich Panel with header content
        """
        return Panel(
            "[bold cyan]Tibber Device Monitor[/bold cyan] - Press Ctrl+C to stop",
            style="bold white on blue",
        )

    def _generate_device_table(self) -> Table:
        """Generate device monitoring table.

        Returns:
            Rich Table with device status
        """
        table = Table(title="Device Status", expand=True)

        table.add_column("Device", style="cyan", no_wrap=True)
        table.add_column("Status", style="green")
        table.add_column("Latest Values", style="yellow")
        table.add_column("Poll Interval", style="blue")
        table.add_column("Last Update", style="magenta")

        with self._lock:
            for device in self.devices:
                device_id = device.id

                # Device name
                device_name = device.name

                # Status indicator
                changed = self._change_indicators.get(device_id, False)
                status = "✓ Updated" if changed else "○ No change"

                # Latest values (show top 3 metrics)
                measurement = self._latest_measurements.get(device_id)
                if measurement:
                    values_str = ", ".join(
                        [f"{k}: {v}" for k, v in list(measurement.values.items())[:3]]
                    )
                    if len(measurement.values) > 3:
                        values_str += f" (+{len(measurement.values) - 3} more)"
                else:
                    values_str = "[dim]No data[/dim]"

                # Poll interval
                interval = self._poll_intervals.get(device_id, 0)
                interval_str = f"{interval:.0f}s"

                # Last update time
                last_poll = self._last_poll_times.get(device_id)
                if last_poll:
                    elapsed = (datetime.now() - last_poll).total_seconds()
                    last_update_str = f"{elapsed:.0f}s ago"
                else:
                    last_update_str = "[dim]Never[/dim]"

                table.add_row(
                    device_name,
                    status,
                    values_str,
                    interval_str,
                    last_update_str,
                )

        return table

    def _update_display_loop(self, live: Live) -> None:
        """Background thread that updates display.

        Args:
            live: Rich Live display instance
        """
        while self._running:
            layout = self._create_display_layout()
            layout["header"].update(self._generate_header())
            layout["body"].update(self._generate_device_table())
            live.update(layout)
            time.sleep(1)  # Update every second

    def start(self) -> Live:
        """Start the display (returns Live context manager).

        Returns:
            Rich Live display instance for context manager usage
        """
        self._running = True

        # Create initial layout
        layout = self._create_display_layout()
        layout["header"].update(self._generate_header())
        layout["body"].update(self._generate_device_table())

        # Create Live display
        live = Live(layout, console=self.console, refresh_per_second=1)

        # Start background update thread
        self._display_thread = threading.Thread(
            target=self._update_display_loop,
            args=(live,),
            daemon=True,
        )
        self._display_thread.start()

        return live

    def stop(self) -> None:
        """Stop the display."""
        self._running = False
        if self._display_thread:
            self._display_thread.join(timeout=2)


class MetricsDisplay:
    """Real-time metrics visualization with sparklines and trends."""

    def __init__(self, devices: list[Device], console: Console, history_size: int = 20):
        """Initialize metrics display.

        Args:
            devices: List of devices to display
            console: Rich console for output
            history_size: Number of historical points to keep for sparklines
        """
        self.devices = devices
        self.console = console
        self.history_size = history_size

        # Thread-safe storage
        self._lock = threading.Lock()

        # Store history of measurements per device per metric
        # Structure: {device_id: {metric_name: deque([values])}}
        self._metric_history: dict[str, dict[str, deque[float]]] = defaultdict(
            lambda: defaultdict(lambda: deque(maxlen=history_size))
        )

        # Latest measurements
        self._latest_measurements: dict[str, HistoricalDataPoint | None] = {}
        self._last_poll_times: dict[str, datetime | None] = {}
        self._change_indicators: dict[str, bool] = {}

        self._running = False
        self._display_thread: threading.Thread | None = None

    def update_device_data(
        self,
        home_id: str,
        device_id: str,
        measurement: HistoricalDataPoint | None,
        interval: float,
        changed: bool,
    ) -> None:
        """Update device data with new measurement.

        Args:
            home_id: Home ID (unused, for compatibility with new DeviceMonitor signature)
            device_id: Device ID
            measurement: Latest measurement or None
            interval: Current poll interval (unused here)
            changed: Whether data changed in last poll
        """
        with self._lock:
            self._latest_measurements[device_id] = measurement
            self._last_poll_times[device_id] = datetime.now()
            self._change_indicators[device_id] = changed

            # Update metric history
            if measurement:
                for metric_name, value in measurement.values.items():
                    # Only store numeric values for sparklines
                    if isinstance(value, (int, float)):
                        self._metric_history[device_id][metric_name].append(float(value))

    def _create_sparkline(self, values: list[float], width: int = 15) -> str:
        """Create a simple sparkline from values.

        Args:
            values: List of numeric values
            width: Width of sparkline in characters

        Returns:
            String representation of sparkline
        """
        if not values or len(values) < 2:
            return "─" * width

        # Normalize values to 0-7 range (for Unicode block characters)
        min_val = min(values)
        max_val = max(values)

        if max_val == min_val:
            # All values the same
            return "─" * width

        # Resample to fit width
        if len(values) > width:
            step = len(values) / width
            sampled = [values[int(i * step)] for i in range(width)]
        else:
            sampled = values + [values[-1]] * (width - len(values))

        # Unicode block characters for sparklines
        blocks = " ▁▂▃▄▅▆▇█"

        sparkline = ""
        for val in sampled:
            normalized = (val - min_val) / (max_val - min_val)
            block_index = int(normalized * (len(blocks) - 1))
            sparkline += blocks[block_index]

        return sparkline

    def _create_trend_indicator(self, values: list[float]) -> str:
        """Create a trend indicator (↑↓→) based on recent values.

        Args:
            values: List of numeric values

        Returns:
            Trend indicator string
        """
        if len(values) < 2:
            return "→"

        recent = values[-5:]  # Look at last 5 values
        if len(recent) < 2:
            return "→"

        first_half = sum(recent[: len(recent) // 2]) / (len(recent) // 2)
        second_half = sum(recent[len(recent) // 2 :]) / (len(recent) - len(recent) // 2)

        if second_half > first_half * 1.05:  # 5% threshold
            return "↑"
        elif second_half < first_half * 0.95:
            return "↓"
        else:
            return "→"

    def _create_display_layout(self) -> Layout:
        """Create the display layout.

        Returns:
            Rich Layout with header and metrics sections
        """
        layout = Layout()
        layout.split(
            Layout(name="header", size=3),
            Layout(name="metrics"),
        )
        return layout

    def _generate_header(self) -> Panel:
        """Generate header panel.

        Returns:
            Rich Panel with header content
        """
        return Panel(
            "[bold cyan]Live Metrics Visualization[/bold cyan] - Press Ctrl+C to stop",
            style="bold white on blue",
        )

    def _generate_metrics_table(self) -> Table:
        """Generate live metrics table with sparklines.

        Returns:
            Rich Table with metrics visualization
        """
        table = Table(title="Device Metrics", expand=True, show_header=True)

        table.add_column("Device", style="cyan", no_wrap=True, width=20)
        table.add_column("Metric", style="yellow", width=25)
        table.add_column("Current", style="green", justify="right", width=12)
        table.add_column("Trend", style="magenta", width=15)
        table.add_column("Sparkline", style="blue", width=18)
        table.add_column("Min/Max", style="dim", width=15)

        with self._lock:
            for device in self.devices:
                device_id = device.id
                measurement = self._latest_measurements.get(device_id)

                if not measurement:
                    # No data yet
                    table.add_row(
                        device.name,
                        "[dim]No data yet[/dim]",
                        "",
                        "",
                        "",
                        "",
                    )
                    continue

                # Get all metrics for this device
                metrics = sorted(measurement.values.keys())

                for i, metric_name in enumerate(metrics):
                    value = measurement.values[metric_name]

                    # Only show numeric metrics
                    if not isinstance(value, (int, float)):
                        continue

                    # Get history for this metric
                    history = list(self._metric_history[device_id][metric_name])

                    # Device name only on first row
                    device_name = device.name if i == 0 else ""

                    # Current value
                    current_val = f"{value:.1f}" if isinstance(value, float) else str(value)

                    # Trend indicator
                    trend = self._create_trend_indicator(history) if len(history) > 1 else "─"

                    # Sparkline
                    sparkline = (
                        self._create_sparkline(history) if len(history) > 1 else "─" * 15
                    )

                    # Min/Max from history
                    if history:
                        min_max = f"{min(history):.1f}/{max(history):.1f}"
                    else:
                        min_max = "─"

                    # Color based on trend
                    if trend == "↑":
                        trend_colored = f"[green]{trend}[/green]"
                    elif trend == "↓":
                        trend_colored = f"[red]{trend}[/red]"
                    else:
                        trend_colored = f"[dim]{trend}[/dim]"

                    table.add_row(
                        device_name,
                        metric_name,
                        current_val,
                        trend_colored,
                        sparkline,
                        min_max,
                    )

        return table

    def _update_display_loop(self, live: Live) -> None:
        """Background thread that updates display.

        Args:
            live: Rich Live display instance
        """
        while self._running:
            layout = self._create_display_layout()
            layout["header"].update(self._generate_header())
            layout["metrics"].update(self._generate_metrics_table())
            live.update(layout)
            time.sleep(1)  # Update every second

    def start(self) -> Live:
        """Start the display (returns Live context manager).

        Returns:
            Rich Live display instance for context manager usage
        """
        self._running = True

        # Create initial layout
        layout = self._create_display_layout()
        layout["header"].update(self._generate_header())
        layout["metrics"].update(self._generate_metrics_table())

        # Create Live display
        live = Live(layout, console=self.console, refresh_per_second=1)

        # Start background update thread
        self._display_thread = threading.Thread(
            target=self._update_display_loop,
            args=(live,),
            daemon=True,
        )
        self._display_thread.start()

        return live

    def stop(self) -> None:
        """Stop the display."""
        self._running = False
        if self._display_thread:
            self._display_thread.join(timeout=2)
