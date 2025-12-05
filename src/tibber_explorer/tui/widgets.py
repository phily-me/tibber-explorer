"""Textual widgets for TUI display."""

import math
from collections import deque

from textual.app import ComposeResult
from textual.containers import ScrollableContainer
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from tibber_explorer.tui.messages import MeasurementUpdate


class TUIHeader(Static):
    """Header widget showing app title."""

    def render(self) -> str:
        """Render header content."""
        return "[bold cyan]Tibber Live Monitor[/bold cyan]"


class TUIStatusBar(Static):
    """Status bar showing selections and shortcuts."""

    homes_count: reactive[int] = reactive(0)
    devices_count: reactive[int] = reactive(0)
    metrics_count: reactive[int] = reactive(0)

    def render(self) -> str:
        """Render status bar content."""
        # Use \[ and \] to escape square brackets in Rich markup
        return (
            f"[cyan]Homes:[/cyan] {self.homes_count} | "
            f"[cyan]Devices:[/cyan] {self.devices_count} | "
            f"[cyan]Metrics:[/cyan] {self.metrics_count} | "
            f"[dim]\\[H]omes \\[D]evices \\[M]etrics \\[Q]uit[/dim]"
        )


class MetricTile(Widget):
    """Single metric visualization tile with sparkline and trend."""

    DEFAULT_CSS = """
    MetricTile {
        background: $panel;
        border: solid $accent;
        padding: 1;
        height: auto;
        min-height: 10;
    }
    MetricTile.changed {
        border: solid $success;
    }
    """

    # Reactive attributes that trigger re-render on change
    device_name: reactive[str] = reactive("Unknown")
    metric_name: reactive[str] = reactive("Unknown")
    current_value: reactive[str] = reactive("--")
    trend: reactive[str] = reactive("→")
    min_value: reactive[str] = reactive("--")
    max_value: reactive[str] = reactive("--")

    def __init__(
        self,
        device_id: str,
        device_name: str,
        metric_name: str,
        history_size: int = 20,
        **kwargs,
    ):
        """Initialize metric tile.

        Args:
            device_id: Device ID for identification
            device_name: Human-readable device name
            metric_name: Metric name to display
            history_size: Number of historical values to keep for sparkline
            **kwargs: Additional widget arguments
        """
        super().__init__(**kwargs)
        self.device_id = device_id
        self.device_name = device_name
        self.metric_name = metric_name

        # History for sparkline
        self.history: deque[float] = deque(maxlen=history_size)

    def render(self) -> str:
        """Render tile content with sparkline and stats."""
        sparkline = self._create_sparkline()

        return f"""[bold cyan]{self.device_name}[/bold cyan]
[yellow]{self.metric_name}[/yellow]

[green bold]{self.current_value}[/green bold] {self.trend}

{sparkline}

[dim]Min: {self.min_value} | Max: {self.max_value}[/dim]"""

    def update_value(self, value: float) -> None:
        """Update tile with new measurement value.

        Args:
            value: New numeric value
        """
        # Skip invalid values (NaN, infinity)
        if not math.isfinite(value):
            return

        # Add to history
        self.history.append(value)

        # Update reactive attributes
        self.current_value = f"{value:.1f}"
        self.trend = self._calculate_trend()

        if self.history:
            self.min_value = f"{min(self.history):.1f}"
            self.max_value = f"{max(self.history):.1f}"

        # Trigger re-render
        self.refresh()

        # Add temporary highlight class for visual feedback
        self.add_class("changed")

        # Schedule highlight removal with safety check
        def remove_highlight() -> None:
            if self.is_mounted:
                self.remove_class("changed")

        self.set_timer(1.0, remove_highlight)

    def _create_sparkline(self, width: int = 20) -> str:
        """Create Unicode sparkline from history.

        Args:
            width: Width of sparkline in characters

        Returns:
            String representation of sparkline
        """
        if not self.history or len(self.history) < 2:
            return "─" * width

        # Filter out any invalid values (NaN, infinity)
        values = [v for v in self.history if math.isfinite(v)]
        if len(values) < 2:
            return "[dim]No valid data[/dim]"

        min_val = min(values)
        max_val = max(values)

        if max_val == min_val:
            # All values the same - flat line
            return "─" * width

        # Resample to fit width if needed
        if len(values) > width:
            step = len(values) / width
            sampled = [values[int(i * step)] for i in range(width)]
        else:
            # Pad with last value if not enough
            sampled = values + [values[-1]] * (width - len(values))

        # Unicode block characters for sparklines
        blocks = " ▁▂▃▄▅▆▇█"

        sparkline = ""
        for val in sampled:
            normalized = (val - min_val) / (max_val - min_val)
            block_index = int(normalized * (len(blocks) - 1))
            sparkline += f"[blue]{blocks[block_index]}[/blue]"

        return sparkline

    def _calculate_trend(self) -> str:
        """Calculate trend indicator from recent values.

        Returns:
            Trend indicator: "↑" (up), "↓" (down), or "→" (stable)
        """
        if len(self.history) < 5:
            return "→"

        recent = list(self.history)[-5:]
        first_half = sum(recent[:2]) / 2
        second_half = sum(recent[3:]) / 2

        if second_half > first_half * 1.05:
            return "[green]↑[/green]"
        elif second_half < first_half * 0.95:
            return "[red]↓[/red]"
        else:
            return "[dim]→[/dim]"


class MetricsGrid(ScrollableContainer):
    """Grid container for metric tiles with auto-layout."""

    # Make can_focus False so it doesn't steal focus from modals
    can_focus = False

    DEFAULT_CSS = """
    MetricsGrid {
        layout: grid;
        grid-size: 3;
        grid-gutter: 1;
        background: $surface;
        padding: 1;
    }
    """

    def __init__(self, **kwargs):
        """Initialize metrics grid.

        Args:
            **kwargs: Additional widget arguments
        """
        super().__init__(**kwargs)

        # Track tiles by (device_id, metric_name)
        self.tiles: dict[tuple[str, str], MetricTile] = {}

        # Track device names for display
        self.device_names: dict[str, str] = {}

        # Selected metrics filter (empty = show all)
        self.selected_metrics: set[str] = set()

    def add_tile(
        self,
        device_id: str,
        device_name: str,
        metric_name: str,
    ) -> None:
        """Add a new metric tile to the grid.

        Args:
            device_id: Device ID
            device_name: Human-readable device name
            metric_name: Metric name
        """
        key = (device_id, metric_name)

        if key not in self.tiles:
            tile = MetricTile(
                device_id=device_id,
                device_name=device_name,
                metric_name=metric_name,
            )
            # Apply filter - hide if metric not in selected set
            if self.selected_metrics and metric_name not in self.selected_metrics:
                tile.display = False
            self.mount(tile)
            self.tiles[key] = tile
            self.device_names[device_id] = device_name

    def remove_tile(self, device_id: str, metric_name: str) -> None:
        """Remove a metric tile from the grid.

        Args:
            device_id: Device ID
            metric_name: Metric name
        """
        key = (device_id, metric_name)

        if key in self.tiles:
            tile = self.tiles[key]
            tile.remove()
            del self.tiles[key]

    def clear_tiles(self) -> None:
        """Remove all metric tiles."""
        # Use list() to copy values to avoid concurrent modification
        for tile in list(self.tiles.values()):
            tile.remove()
        self.tiles.clear()

    def update_measurement(self, message: MeasurementUpdate) -> None:
        """Update tiles with new measurement data.

        Args:
            message: Measurement update message from monitor bridge
        """
        if not message.measurement:
            return

        device_id = message.device_id

        # Get device name (fallback to ID if not tracked)
        device_name = self.device_names.get(device_id, device_id[:8])

        # Update or create tiles for each metric
        for metric_name, value in message.measurement.values.items():
            # Only handle numeric values
            if not isinstance(value, (int, float)):
                self.app.log(f"Skipping non-numeric value for {metric_name}: {type(value)}")
                continue

            key = (device_id, metric_name)

            # Create tile if doesn't exist
            if key not in self.tiles:
                self.app.log(f"Creating tile for {device_name} - {metric_name}")
                self.add_tile(device_id, device_name, metric_name)

            # Update existing tile
            tile = self.tiles[key]
            tile.update_value(float(value))
            self.app.log(f"Updated tile {device_name}/{metric_name} = {value}")

    def update_device_name(self, device_id: str, device_name: str) -> None:
        """Update device name for display.

        Args:
            device_id: Device ID
            device_name: Human-readable device name
        """
        self.device_names[device_id] = device_name

        # Update all tiles for this device
        # Use list() to copy items to avoid concurrent modification issues
        for (dev_id, _), tile in list(self.tiles.items()):
            if dev_id == device_id:
                tile.device_name = device_name

    def set_metric_filter(self, selected_metrics: set[str]) -> None:
        """Set which metrics to display.

        Args:
            selected_metrics: Set of metric names to show (empty = show all)
        """
        self.selected_metrics = selected_metrics
        self._apply_metric_filter()

    def _apply_metric_filter(self) -> None:
        """Apply metric filter to show/hide tiles."""
        # Use list() to copy items to avoid concurrent modification issues
        for (device_id, metric_name), tile in list(self.tiles.items()):
            if not self.selected_metrics or metric_name in self.selected_metrics:
                tile.display = True
            else:
                tile.display = False
