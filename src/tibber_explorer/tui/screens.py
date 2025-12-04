"""Textual screens for TUI."""

from textual.app import ComposeResult
from textual.screen import Screen

from tibber_explorer.tui.messages import MeasurementUpdate, SelectionChanged
from tibber_explorer.tui.widgets import MetricsGrid, TUIHeader, TUIStatusBar


class MainScreen(Screen):
    """Main monitoring screen with metrics grid."""

    def compose(self) -> ComposeResult:
        """Compose screen layout.

        Yields:
            Widget instances for screen layout
        """
        yield TUIHeader()
        yield MetricsGrid()
        yield TUIStatusBar()

    def on_mount(self) -> None:
        """Initialize screen on mount."""
        # Get initial counts from app
        from tibber_explorer.tui.app import TibberLiveTUI

        app = self.app
        if isinstance(app, TibberLiveTUI):
            status_bar = self.query_one(TUIStatusBar)
            status_bar.homes_count = len(app.selected_homes)
            status_bar.devices_count = len(app.selected_devices)
            status_bar.metrics_count = len(app.selected_metrics)
            self.log(
                f"Initial counts: homes={status_bar.homes_count}, "
                f"devices={status_bar.devices_count}, "
                f"metrics={status_bar.metrics_count}"
            )

    def on_measurement_update(self, message: MeasurementUpdate) -> None:
        """Handle measurement updates from monitor bridge.

        Args:
            message: Measurement update message
        """
        # Forward to MetricsGrid for tile updates
        try:
            self.log(f"Received measurement update for device {message.device_id}")

            metrics_grid = self.query_one(MetricsGrid)
            metrics_grid.update_measurement(message)

            # Track metrics that appear
            from tibber_explorer.tui.app import TibberLiveTUI
            app = self.app

            if message.measurement:
                self.log(f"Measurement has {len(message.measurement.values)} values")

                if isinstance(app, TibberLiveTUI):
                    # Add discovered metrics to app's set
                    new_metrics = set(message.measurement.values.keys())
                    if new_metrics - app.selected_metrics:
                        app.selected_metrics.update(new_metrics)
                        # Update status bar
                        status_bar = self.query_one(TUIStatusBar)
                        status_bar.metrics_count = len(app.selected_metrics)
                        self.log(f"Updated metrics count to {status_bar.metrics_count}")
            else:
                self.log("Measurement is None")
        except Exception as e:
            self.log(f"Error handling measurement update: {e}")

    def on_selection_changed(self, message: SelectionChanged) -> None:
        """Handle selection changes from modals.

        Args:
            message: Selection changed message
        """
        # Update status bar counts
        try:
            status_bar = self.query_one(TUIStatusBar)

            # Only update counts that were changed (not None)
            if message.homes is not None:
                status_bar.homes_count = len(message.homes)
                self.log(f"Updated homes count: {status_bar.homes_count}")

            if message.devices is not None:
                status_bar.devices_count = len(message.devices)
                self.log(f"Updated devices count: {status_bar.devices_count}")

            if message.metrics is not None:
                status_bar.metrics_count = len(message.metrics)
                self.log(f"Updated metrics count: {status_bar.metrics_count}")
        except Exception as e:
            self.log(f"Error updating status bar: {e}")
