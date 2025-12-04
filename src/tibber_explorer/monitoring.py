"""Real-time monitoring of Tibber devices with smart polling."""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from tibber_explorer.client import TibberAPIClient
from tibber_explorer.models import Device, HistoricalDataPoint
from tibber_explorer.persistence import Database

logger = logging.getLogger(__name__)


@dataclass
class MonitorConfig:
    """Configuration for device monitoring.

    Attributes:
        min_poll_interval: Minimum seconds between polls (when changes detected)
        max_poll_interval: Maximum seconds between polls (when no changes)
        backoff_multiplier: Factor to increase interval when no changes detected
    """

    min_poll_interval: float
    max_poll_interval: float
    backoff_multiplier: float = 2.0


class DeviceMonitor:
    """Monitor Tibber devices with adaptive polling strategy.

    Polls devices for new measurements, detects changes, and persists data
    efficiently. Uses adaptive polling intervals to minimize API calls while
    maintaining responsiveness to changes.
    """

    def __init__(
        self,
        api_client: TibberAPIClient,
        database: Database,
        config: MonitorConfig,
        display_callback: Any | None = None,
    ):
        """Initialize device monitor.

        Args:
            api_client: Tibber API client for fetching device data
            database: Database for persisting measurements
            config: Monitoring configuration
            display_callback: Optional callback for real-time display updates
        """
        self.api_client = api_client
        self.database = database
        self.config = config
        self.display_callback = display_callback

        # Track last seen measurements per device for change detection
        # Key: (home_id, device_id) tuple
        self._last_measurements: dict[tuple[str, str], dict[str, Any]] = {}

        # Track current polling interval per device
        # Key: (home_id, device_id) tuple
        self._current_intervals: dict[tuple[str, str], float] = {}

        # Flag to stop monitoring loop
        self._should_stop = False

    def poll_device(self, home_id: str, device: Device) -> bool:
        """Poll a device for new measurements.

        Fetches device history or real-time data, detects changes, and saves new measurements.
        Handles pagination automatically for historical data.

        Args:
            home_id: ID of the home containing the device
            device: Device to poll

        Returns:
            True if changes were detected and saved, False otherwise
        """
        try:
            # Check if device supports historical data
            has_history = (
                device.supported_history
                and device.supported_history.resolutions
                and len(device.supported_history.resolutions) > 0
            )

            if has_history:
                # Use historical data endpoint
                return self._poll_historical_data(home_id, device)
            else:
                # Use real-time data from capabilities
                return self._poll_realtime_data(home_id, device)

        except Exception as e:
            logger.error(f"Error polling device {device.id} in home {home_id}: {e}")
            return False

    def _poll_historical_data(self, home_id: str, device: Device) -> bool:
        """Poll device using historical data endpoint.

        Args:
            home_id: ID of the home containing the device
            device: Device to poll

        Returns:
            True if changes were detected and saved, False otherwise
        """
        resolution = device.supported_history.resolutions[0]

        # Fetch all pages of history (last 24 hours)
        all_measurements: list[HistoricalDataPoint] = []
        cursor = None
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat()

        while True:
            history = self.api_client.get_device_history(
                home_id=home_id,
                device_id=device.id,
                cursor=cursor,
                resolution=resolution,
                since=since if cursor is None else None,
            )

            all_measurements.extend(history.data)

            if not history.page_info.has_next_page:
                break

            cursor = history.page_info.end_cursor

        if not all_measurements:
            return False

        # Get the most recent measurement for change detection
        latest = all_measurements[0]

        # Use (home_id, device_id) as key for multi-home support
        device_key = (home_id, device.id)

        # Check if this is new data (first poll or values changed)
        if device_key not in self._last_measurements:
            # First poll - always save
            self._last_measurements[device_key] = latest.values
            self.database.save_measurements(
                device_id=device.id,
                measurements=all_measurements,
            )
            return True

        # Compare with last seen values
        if latest.values != self._last_measurements[device_key]:
            # Values changed - save and update
            self._last_measurements[device_key] = latest.values
            self.database.save_measurements(
                device_id=device.id,
                measurements=all_measurements,
            )
            return True

        # No changes detected
        return False

    def _poll_realtime_data(self, home_id: str, device: Device) -> bool:
        """Poll device using real-time data from capabilities.

        Args:
            home_id: ID of the home containing the device
            device: Device to poll

        Returns:
            True if changes were detected and saved, False otherwise
        """
        # Fetch fresh device data to get current capabilities
        current_device = self.api_client.get_device(home_id, device.id)

        if not current_device.capabilities:
            logger.debug(f"Device {device.id} has no capabilities, skipping")
            return False

        # Extract current values from capabilities
        # Note: capabilities are dicts, not objects (list[Any] in model)
        values = {}
        for capability in current_device.capabilities:
            if isinstance(capability, dict):
                cap_id = capability.get("id")
                cap_value = capability.get("value")
                if cap_id and cap_value is not None:
                    values[cap_id] = cap_value
            else:
                # Fallback for object-style capabilities
                if hasattr(capability, "value") and capability.value is not None:
                    values[capability.id] = capability.value

        if not values:
            return False

        # Create a measurement from current values
        measurement = HistoricalDataPoint(
            timestamp=datetime.now(UTC),
            values=values,
        )

        # Use (home_id, device_id) as key for multi-home support
        device_key = (home_id, device.id)

        # Check if this is new data (first poll or values changed)
        if device_key not in self._last_measurements:
            # First poll - always save
            self._last_measurements[device_key] = values
            self.database.save_measurements(
                device_id=device.id,
                measurements=[measurement],
            )
            return True

        # Compare with last seen values
        if values != self._last_measurements[device_key]:
            # Values changed - save and update
            self._last_measurements[device_key] = values
            self.database.save_measurements(
                device_id=device.id,
                measurements=[measurement],
            )
            return True

        # No changes detected
        return False

    def get_current_interval(self, home_id: str, device_id: str) -> float:
        """Get the current polling interval for a device.

        Args:
            home_id: ID of the home containing the device
            device_id: ID of the device

        Returns:
            Current polling interval in seconds
        """
        device_key = (home_id, device_id)
        return self._current_intervals.get(device_key, self.config.min_poll_interval)

    def update_interval(self, home_id: str, device_id: str, changed: bool) -> None:
        """Update polling interval based on change detection.

        If changes detected: reset to minimum interval
        If no changes: increase interval (up to maximum)

        Args:
            home_id: ID of the home containing the device
            device_id: ID of the device
            changed: Whether changes were detected in last poll
        """
        device_key = (home_id, device_id)
        if changed:
            # Reset to minimum interval on change
            self._current_intervals[device_key] = self.config.min_poll_interval
        else:
            # Increase interval (backoff)
            current = self.get_current_interval(home_id, device_id)
            new_interval = min(
                current * self.config.backoff_multiplier,
                self.config.max_poll_interval,
            )
            self._current_intervals[device_key] = new_interval

    def _get_latest_measurement(self, home_id: str, device_id: str) -> Any:
        """Get the latest measurement for a device.

        Args:
            home_id: ID of the home containing the device
            device_id: Device ID

        Returns:
            HistoricalDataPoint with latest measurement or None
        """
        from datetime import UTC

        from tibber_explorer.models import HistoricalDataPoint

        device_key = (home_id, device_id)
        if device_key in self._last_measurements:
            return HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values=self._last_measurements[device_key],
            )
        return None

    def monitor_devices(self, devices_with_homes: list[tuple[str, Device]]) -> None:
        """Monitor multiple devices across potentially multiple homes with adaptive polling.

        Continuously polls devices until stopped. Each device has its own
        polling interval that adapts based on change detection.

        Args:
            devices_with_homes: List of (home_id, device) tuples to monitor
        """
        logger.info(f"Starting monitoring for {len(devices_with_homes)} device(s)")

        # Track last poll time per device (using device_key)
        last_poll_times: dict[tuple[str, str], float] = {}

        while not self._should_stop:
            current_time = time.time()

            for home_id, device in devices_with_homes:
                device_key = (home_id, device.id)

                # Check if it's time to poll this device
                last_poll = last_poll_times.get(device_key, 0)
                interval = self.get_current_interval(home_id, device.id)

                if current_time - last_poll >= interval:
                    # Poll the device
                    logger.debug(f"Polling {device.name} (home: {home_id})")
                    changed = self.poll_device(home_id, device)

                    if changed:
                        logger.info(f"✓ {device.name}: Data updated")

                    # Update interval based on results
                    self.update_interval(home_id, device.id, changed)

                    # Notify display if callback provided
                    if self.display_callback:
                        latest_measurement = self._get_latest_measurement(home_id, device.id)
                        interval = self.get_current_interval(home_id, device.id)
                        self.display_callback(
                            home_id, device.id, latest_measurement, interval, changed
                        )

                    # Update last poll time
                    last_poll_times[device_key] = current_time

            # Small sleep to prevent busy-waiting
            time.sleep(0.1)

        logger.info("Monitoring stopped")

    def stop(self) -> None:
        """Stop the monitoring loop gracefully."""
        logger.info("Stopping monitor...")
        self._should_stop = True
