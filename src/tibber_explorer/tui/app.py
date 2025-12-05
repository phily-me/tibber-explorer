"""Main Textual application for live monitoring TUI."""

import logging

from textual.app import App, ComposeResult
from textual.binding import Binding

from tibber_explorer.client import TibberAPIClient
from tibber_explorer.persistence import Database
from tibber_explorer.tui.bridge import MonitorBridge
from tibber_explorer.tui.messages import MeasurementUpdate, MonitorError, SelectionChanged
from tibber_explorer.tui.screens import MainScreen
from tibber_explorer.tui.state import TUIStateManager

logger = logging.getLogger(__name__)


class TibberLiveTUI(App):
    """Main TUI application for live device monitoring.

    Integrates monitoring bridge, state management, and interactive UI.
    """

    CSS_PATH = "styles.tcss"

    BINDINGS = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("h", "select_homes", "Select Homes"),
        Binding("d", "select_devices", "Select Devices"),
        Binding("m", "select_metrics", "Select Metrics"),
        Binding("r", "refresh", "Refresh"),
    ]

    def __init__(
        self,
        api: TibberAPIClient,
        database: Database,
        initial_home_id: str | None = None,
        initial_device_id: str | None = None,
        min_interval: int = 60,
        max_interval: int = 3600,
    ):
        """Initialize TUI application.

        Args:
            api: Tibber API client
            database: Database for persistence
            initial_home_id: Optional initial home ID from CLI
            initial_device_id: Optional initial device ID from CLI
            min_interval: Minimum poll interval in seconds
            max_interval: Maximum poll interval in seconds
        """
        super().__init__()

        self.api = api
        self.database = database
        self.initial_home_id = initial_home_id
        self.initial_device_id = initial_device_id
        self.min_interval = min_interval
        self.max_interval = max_interval

        # State management
        self.state_manager = TUIStateManager()

        # Monitor bridge
        self.monitor_bridge: MonitorBridge | None = None

        # Current selections
        self.selected_homes: set[str] = set()
        self.selected_devices: set[str] = set()
        self.selected_metrics: set[str] = set()

        # Device display names cache (device_id -> "HomeName > DeviceName")
        self.device_display_names: dict[str, str] = {}

        # Set after init completes
        self._init_complete = False

    def compose(self) -> ComposeResult:
        """Compose the app's widgets."""
        from tibber_explorer.tui.widgets import TUIHeader, MetricsGrid, TUIStatusBar

        yield TUIHeader()
        yield MetricsGrid()
        yield TUIStatusBar()

    def on_mount(self) -> None:
        """Initialize application on mount."""
        self.call_later(self._delayed_init)

    def _delayed_init(self) -> None:
        """Delayed initialization - called after mount."""
        self.run_worker(self._async_init(), exclusive=True)

    async def _async_init(self) -> None:
        """Async initialization after mount."""
        try:
            # Load persistent state or use CLI arguments
            state = self.state_manager.load_state()

            if self.initial_home_id:
                self.selected_homes = {self.initial_home_id}
                if self.initial_device_id:
                    self.selected_devices = {self.initial_device_id}
                logger.info(f"Using CLI args: {len(self.selected_homes)} homes")
            elif state and state.get("selected_homes"):
                # Restore state only if it has homes
                self.selected_homes = state.get("selected_homes", set())
                self.selected_devices = state.get("selected_devices", set())
                self.selected_metrics = state.get("selected_metrics", set())
                logger.info(f"Restored state: {len(self.selected_homes)} homes")
            else:
                # Default: select all homes (state is None OR state has no homes)
                try:
                    homes = self.api.get_homes()
                    self.selected_homes = {h.id for h in homes}
                    logger.info(f"Fetched {len(self.selected_homes)} homes from API")
                except Exception as e:
                    logger.error(f"Failed to fetch homes: {e}", exc_info=True)
                    self.selected_homes = set()

            # Start monitoring
            await self.start_monitoring()

            # Update status bar with counts
            self._update_status_bar()
        except Exception as e:
            logger.error(f"Error in async init: {e}", exc_info=True)

    def _update_status_bar(self) -> None:
        """Update status bar with current counts."""
        try:
            from tibber_explorer.tui.widgets import TUIStatusBar
            status_bar = self.query_one(TUIStatusBar)
            status_bar.homes_count = len(self.selected_homes)
            status_bar.devices_count = len(self.selected_devices)
            status_bar.metrics_count = len(self.selected_metrics)
        except Exception as e:
            logger.warning(f"Could not update status bar: {e}")

    def on_measurement_update(self, message: MeasurementUpdate) -> None:
        """Handle measurement updates from monitor bridge - forward to grid."""
        try:
            from tibber_explorer.tui.widgets import MetricsGrid
            metrics_grid = self.query_one(MetricsGrid)

            # Ensure device name is set before processing measurement
            # This fixes timing issue where measurements arrive before names are set
            if message.device_id in self.device_display_names:
                metrics_grid.update_device_name(
                    message.device_id, self.device_display_names[message.device_id]
                )

            metrics_grid.update_measurement(message)

            # Track metrics as they arrive
            if message.measurement:
                new_metrics = set(message.measurement.values.keys())
                if new_metrics - self.selected_metrics:
                    self.selected_metrics.update(new_metrics)
                    self._update_status_bar()
        except Exception as e:
            logger.warning(f"Error processing measurement: {e}")

    def on_monitor_error(self, message: MonitorError) -> None:
        """Handle monitor errors - show error to user."""
        logger.error(f"Monitor error: {message.error}")
        try:
            from tibber_explorer.tui.widgets import TUIHeader
            header = self.query_one(TUIHeader)
            # Update header to show error state
            header.styles.background = "darkred"
            self.notify(
                f"Monitor error: {message.error}",
                severity="error",
                timeout=10,
            )
        except Exception as e:
            logger.warning(f"Could not show error in UI: {e}")

    async def start_monitoring(self) -> None:
        """Start the monitoring bridge with current selections."""
        try:
            logger.info(f"start_monitoring called with homes={len(self.selected_homes)}, "
                       f"devices={len(self.selected_devices)}")

            if self.monitor_bridge:
                logger.info("Stopping existing monitor bridge")
                await self.monitor_bridge.stop()

            logger.info("Creating new MonitorBridge")
            self.monitor_bridge = MonitorBridge(
                api=self.api,
                database=self.database,
                selected_homes=self.selected_homes,
                selected_devices=self.selected_devices,
                min_interval=self.min_interval,
                max_interval=self.max_interval,
                message_callback=self.post_message,
            )

            # Phase 1: Get device info (doesn't start polling yet)
            logger.info("Calling monitor_bridge.start()")
            device_ids, device_display_names, home_names = await self.monitor_bridge.start()
            logger.info(f"Monitor bridge prepared, discovered {len(device_ids)} devices")

            # Store device display names on the app for measurement processing
            self.device_display_names = device_display_names

            # Update MetricsGrid with device display names (includes home prefix)
            if device_display_names:
                from tibber_explorer.tui.widgets import MetricsGrid
                try:
                    metrics_grid = self.query_one(MetricsGrid)
                    for device_id, display_name in device_display_names.items():
                        metrics_grid.update_device_name(device_id, display_name)
                    logger.info(f"Updated device names: {list(device_display_names.values())[:3]}...")
                except Exception as e:
                    logger.warning(f"Could not update device names: {e}")

            # Update device selection if empty (auto-discovered all devices)
            if not self.selected_devices and device_ids:
                self.selected_devices = device_ids
                logger.info(f"Auto-selected {len(device_ids)} devices: {list(device_ids)[:3]}...")

                # Update status bar
                self.post_message(
                    SelectionChanged(
                        homes=self.selected_homes,
                        devices=self.selected_devices,
                        metrics=self.selected_metrics,
                    )
                )
            else:
                logger.info(f"Devices already selected: {len(self.selected_devices)}")

            # Phase 2: Now start polling (after device names are set up)
            self.monitor_bridge.start_polling()
            logger.info("Monitor bridge polling started")
        except Exception as e:
            logger.error(f"Failed to start monitoring: {e}", exc_info=True)
            # Don't crash - just log the error

    async def on_unmount(self) -> None:
        """Cleanup on exit."""
        logger.info("TUI unmounting")

        # Stop monitoring
        if self.monitor_bridge:
            await self.monitor_bridge.stop()

        # Save state
        self.save_state()

    def save_state(self) -> None:
        """Save current selections to persistent storage."""
        self.state_manager.save_state(
            {
                "selected_homes": self.selected_homes,
                "selected_devices": self.selected_devices,
                "selected_metrics": self.selected_metrics,
            }
        )

    async def action_select_homes(self) -> None:
        """Show home selection modal."""
        from tibber_explorer.tui.modals import HomeSelectorModal

        def on_selection(home_ids: set[str]) -> None:
            """Handle home selection callback.

            Args:
                home_ids: Selected home IDs
            """
            if home_ids != self.selected_homes:
                logger.info(f"Home selection changed: {len(home_ids)} homes")
                self.selected_homes = home_ids

                # Clear device selection if homes changed
                self.selected_devices = set()

                # Save state and refresh monitoring
                self.save_state()
                self.call_later(self.start_monitoring)

                # Post selection change message
                self.post_message(
                    SelectionChanged(
                        homes=self.selected_homes,
                        devices=self.selected_devices,
                        metrics=self.selected_metrics,
                    )
                )

        try:
            self.push_screen(
                HomeSelectorModal(self.api, self.selected_homes), callback=on_selection
            )
        except Exception as e:
            logger.error(f"Failed to open home selector: {e}", exc_info=True)

    async def action_select_devices(self) -> None:
        """Show device selection modal."""
        from tibber_explorer.tui.modals import DeviceSelectorModal

        if not self.selected_homes:
            logger.warning("No homes selected, cannot select devices")
            return

        def on_selection(device_ids: set[str]) -> None:
            """Handle device selection callback.

            Args:
                device_ids: Selected device IDs
            """
            if device_ids != self.selected_devices:
                logger.info(f"Device selection changed: {len(device_ids)} devices")
                self.selected_devices = device_ids

                # Save state and refresh monitoring
                self.save_state()
                self.call_later(self.start_monitoring)

                # Post selection change message
                self.post_message(
                    SelectionChanged(
                        homes=self.selected_homes,
                        devices=self.selected_devices,
                        metrics=self.selected_metrics,
                    )
                )

        try:
            self.push_screen(
                DeviceSelectorModal(self.api, self.selected_homes, self.selected_devices),
                callback=on_selection,
            )
        except Exception as e:
            logger.error(f"Failed to open device selector: {e}", exc_info=True)

    async def action_select_metrics(self) -> None:
        """Show metric selection modal."""
        from tibber_explorer.tui.modals import MetricSelectorModal

        def on_selection(metric_names: set[str]) -> None:
            """Handle metric selection callback.

            Args:
                metric_names: Selected metric names
            """
            if metric_names != self.selected_metrics:
                logger.info(f"Metric selection changed: {len(metric_names)} metrics")
                self.selected_metrics = metric_names

                # Save state (no need to refresh monitoring, metrics filter on display)
                self.save_state()

                # Post selection change message
                self.post_message(
                    SelectionChanged(
                        homes=self.selected_homes,
                        devices=self.selected_devices,
                        metrics=self.selected_metrics,
                    )
                )

                # Apply metric filter to grid
                from tibber_explorer.tui.widgets import MetricsGrid
                try:
                    metrics_grid = self.query_one(MetricsGrid)
                    metrics_grid.set_metric_filter(metric_names)
                    self._update_status_bar()
                except Exception as e:
                    logger.warning(f"Could not apply metric filter: {e}")

        try:
            self.push_screen(
                MetricSelectorModal(self.database, self.selected_devices, self.selected_metrics),
                callback=on_selection,
            )
        except Exception as e:
            logger.error(f"Failed to open metric selector: {e}", exc_info=True)

    async def action_refresh(self) -> None:
        """Refresh monitoring with current selections."""
        logger.info("Refreshing monitoring...")
        await self.start_monitoring()

    async def action_quit(self) -> None:
        """Quit the application."""
        logger.info("Quitting TUI")
        await self.on_unmount()
        self.exit()
