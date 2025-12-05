"""Bridge between threaded DeviceMonitor and async Textual event loop."""

import asyncio
import logging
import queue
import threading
from typing import Callable

from tibber_explorer.client import TibberAPIClient
from tibber_explorer.models import Device, HistoricalDataPoint
from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig
from tibber_explorer.persistence import Database
from tibber_explorer.tui.messages import MeasurementUpdate, MonitorError

logger = logging.getLogger(__name__)


class MonitorBridge:
    """Bridge between threaded DeviceMonitor and async Textual.

    Runs DeviceMonitor in a background thread and converts callbacks
    to async Textual messages via a thread-safe queue.
    """

    def __init__(
        self,
        api: TibberAPIClient,
        database: Database,
        selected_homes: set[str],
        selected_devices: set[str],
        min_interval: int,
        max_interval: int,
        message_callback: Callable[[MeasurementUpdate], None],
    ):
        """Initialize monitor bridge.

        Args:
            api: Tibber API client
            database: Database for persistence
            selected_homes: Set of selected home IDs to monitor
            selected_devices: Set of selected device IDs to monitor (empty = all)
            min_interval: Minimum poll interval in seconds
            max_interval: Maximum poll interval in seconds
            message_callback: Callback to post messages to Textual app
        """
        self.api = api
        self.database = database
        self.selected_homes = selected_homes
        self.selected_devices = selected_devices
        self.min_interval = min_interval
        self.max_interval = max_interval
        self.message_callback = message_callback

        # Thread-safe queue for monitor → main thread communication
        self.update_queue: queue.Queue[dict] = queue.Queue()

        # Monitor thread components
        self.monitor_thread: threading.Thread | None = None
        self.monitor: DeviceMonitor | None = None
        self._stop_event = threading.Event()

        # Async poller task
        self.poller_task: asyncio.Task | None = None

        # State tracking for safe lifecycle management
        self._initialized = False
        self._devices_to_monitor: list[tuple[str, Device]] = []
        self._thread_error: str | None = None

    async def start(self) -> tuple[set[str], dict[str, str], dict[str, str]]:
        """Prepare monitoring and return device info (does NOT start polling yet).

        Call start_polling() after setting up device names to begin receiving data.

        Returns:
            Tuple of (device_ids, device_display_names, home_names)
        """
        logger.info("MonitorBridge.start() called")

        # Fetch home names first
        home_names: dict[str, str] = {}
        try:
            homes = self.api.get_homes()
            home_names = {h.id: h.name for h in homes}
        except Exception as e:
            logger.warning(f"Could not fetch home names: {e}")

        # Collect devices to monitor based on selections
        logger.info(f"Collecting devices for homes: {self.selected_homes}")
        self._devices_to_monitor = self._collect_devices()
        logger.info(f"Collected {len(self._devices_to_monitor)} devices to monitor")

        if not self._devices_to_monitor:
            logger.warning("No devices to monitor - returning empty sets")
            return (set(), {}, home_names)

        logger.info(f"Starting monitor bridge for {len(self._devices_to_monitor)} device(s)")

        # Extract device IDs and build display names with home prefix
        device_ids = {device.id for _, device in self._devices_to_monitor}
        device_display_names: dict[str, str] = {}
        for home_id, device in self._devices_to_monitor:
            home_name = home_names.get(home_id, home_id[:8])
            device_display_names[device.id] = f"{home_name} > {device.name}"

        # Create monitor config
        config = MonitorConfig(
            min_poll_interval=self.min_interval,
            max_poll_interval=self.max_interval,
        )

        # Create monitor with callback
        self.monitor = DeviceMonitor(
            api_client=self.api,
            database=self.database,
            config=config,
            display_callback=self._on_measurement_update,
        )

        # Mark as initialized - ready for start_polling()
        self._initialized = True

        # Return discovered devices and their display names
        # Caller should call start_polling() after setting up device names
        return (device_ids, device_display_names, home_names)

    def start_polling(self) -> None:
        """Start the monitor thread and async poller.

        Call this AFTER setting up device names from start() return value.

        Raises:
            RuntimeError: If start() was not called first
        """
        if not self._initialized:
            raise RuntimeError("start() must be called before start_polling()")

        if not self._devices_to_monitor:
            logger.warning("No devices to monitor - skipping polling start")
            return

        # Reset thread error state
        self._thread_error = None

        logger.info("Starting monitor thread and poller")

        # Start monitor thread
        self.monitor_thread = threading.Thread(
            target=self._run_monitor,
            args=(self._devices_to_monitor,),
            daemon=True,
            name="MonitorThread",
        )
        self.monitor_thread.start()

        # Start async poller
        self.poller_task = asyncio.create_task(self._poll_queue())

    def _collect_devices(self) -> list[tuple[str, Device]]:
        """Collect (home_id, device) pairs based on selections.

        Returns:
            List of (home_id, device) tuples to monitor
        """
        result = []

        for home_id in self.selected_homes:
            try:
                devices = self.api.get_devices(home_id)

                for device in devices:
                    # If selected_devices is empty, monitor all
                    # Otherwise, only monitor selected devices
                    if not self.selected_devices or device.id in self.selected_devices:
                        result.append((home_id, device))

            except Exception as e:
                logger.error(f"Error collecting devices for home {home_id}: {e}")

        return result

    def _run_monitor(self, devices_with_homes: list[tuple[str, Device]]) -> None:
        """Run DeviceMonitor in background thread.

        Args:
            devices_with_homes: List of (home_id, device) tuples to monitor
        """
        try:
            logger.info("Monitor thread started")
            if self.monitor is None:
                raise RuntimeError("Monitor not initialized")
            self.monitor.monitor_devices(devices_with_homes)
        except Exception as e:
            # Capture error for detection by poller
            self._thread_error = str(e)
            logger.error(f"Monitor thread error: {e}")
        finally:
            logger.info("Monitor thread stopped")

    def _on_measurement_update(
        self,
        home_id: str,
        device_id: str,
        measurement: HistoricalDataPoint | None,
        interval: float,
        changed: bool,
    ) -> None:
        """Callback from DeviceMonitor (runs in monitor thread).

        Pushes update to thread-safe queue for async processing.

        Args:
            home_id: Home ID
            device_id: Device ID
            measurement: Latest measurement or None
            interval: Current polling interval
            changed: Whether data changed
        """
        try:
            # Push to queue (thread-safe)
            self.update_queue.put(
                {
                    "home_id": home_id,
                    "device_id": device_id,
                    "measurement": measurement,
                    "interval": interval,
                    "changed": changed,
                }
            )
        except Exception as e:
            logger.error(f"Error queueing update: {e}")

    async def _poll_queue(self) -> None:
        """Poll queue for updates and post Textual messages.

        Runs at 10 Hz to check for new measurement updates.
        Also monitors thread health and posts errors if thread dies.
        """
        logger.info("Queue poller started")
        thread_death_notified = False

        try:
            while not self._stop_event.is_set():
                # Check if monitor thread died unexpectedly
                if (
                    self.monitor_thread is not None
                    and not self.monitor_thread.is_alive()
                    and not thread_death_notified
                ):
                    thread_death_notified = True
                    error_msg = self._thread_error or "Monitor thread stopped unexpectedly"
                    logger.error(f"Monitor thread died: {error_msg}")
                    self.message_callback(
                        MonitorError(error_msg, recoverable=True)
                    )
                    # Continue polling in case there are queued updates to drain

                try:
                    # Non-blocking queue check
                    update = self.update_queue.get_nowait()

                    # Post message to Textual app
                    self.message_callback(
                        MeasurementUpdate(
                            home_id=update["home_id"],
                            device_id=update["device_id"],
                            measurement=update["measurement"],
                            interval=update["interval"],
                            changed=update["changed"],
                        )
                    )

                except queue.Empty:
                    pass

                # Sleep to avoid busy-wait (10 Hz polling)
                await asyncio.sleep(0.1)

        except asyncio.CancelledError:
            logger.info("Queue poller cancelled")
            raise
        finally:
            logger.info("Queue poller stopped")

    async def stop(self) -> None:
        """Stop monitoring and async poller gracefully."""
        logger.info("Stopping monitor bridge...")

        # Reset state
        self._initialized = False

        # Signal stop
        self._stop_event.set()

        # Stop monitor
        if self.monitor:
            self.monitor.stop()

        # Wait for monitor thread
        if self.monitor_thread and self.monitor_thread.is_alive():
            self.monitor_thread.join(timeout=2.0)
            if self.monitor_thread.is_alive():
                logger.warning("Monitor thread did not stop gracefully")

        # Cancel poller task
        if self.poller_task and not self.poller_task.done():
            self.poller_task.cancel()
            try:
                await self.poller_task
            except asyncio.CancelledError:
                pass

        logger.info("Monitor bridge stopped")

    async def refresh_monitoring(
        self,
        selected_homes: set[str],
        selected_devices: set[str],
    ) -> tuple[set[str], dict[str, str], dict[str, str]]:
        """Refresh monitoring with new selections.

        Stops current monitoring and restarts with new selections.
        Caller should call start_polling() after setting up device names.

        Args:
            selected_homes: New set of selected home IDs
            selected_devices: New set of selected device IDs

        Returns:
            Tuple of (device_ids, device_display_names, home_names)
        """
        logger.info("Refreshing monitoring with new selections")

        # Stop current monitoring
        await self.stop()

        # Update selections
        self.selected_homes = selected_homes
        self.selected_devices = selected_devices

        # Clear stop event for restart
        self._stop_event.clear()

        # Restart monitoring (caller should call start_polling() after)
        return await self.start()
