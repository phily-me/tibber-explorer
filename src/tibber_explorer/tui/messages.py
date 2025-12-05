"""Custom Textual messages for TUI communication."""

from textual.message import Message

from tibber_explorer.models import HistoricalDataPoint


class MeasurementUpdate(Message):
    """Posted when a device measurement is updated from monitoring thread."""

    def __init__(
        self,
        home_id: str,
        device_id: str,
        measurement: HistoricalDataPoint | None,
        interval: float,
        changed: bool,
    ):
        """Initialize measurement update message.

        Args:
            home_id: ID of the home containing the device
            device_id: ID of the device
            measurement: Latest measurement data or None
            interval: Current polling interval in seconds
            changed: Whether the data changed in the last poll
        """
        super().__init__()
        self.home_id = home_id
        self.device_id = device_id
        self.measurement = measurement
        self.interval = interval
        self.changed = changed


class SelectionChanged(Message):
    """Posted when user changes home/device/metric selections via modals."""

    def __init__(
        self,
        homes: set[str] | None = None,
        devices: set[str] | None = None,
        metrics: set[str] | None = None,
    ):
        """Initialize selection changed message.

        Args:
            homes: Set of selected home IDs (None means no change)
            devices: Set of selected device IDs (None means no change)
            metrics: Set of selected metric names (None means no change)
        """
        super().__init__()
        self.homes = homes
        self.devices = devices
        self.metrics = metrics


class MonitorError(Message):
    """Posted when the monitor encounters an error."""

    def __init__(self, error: str, recoverable: bool = True):
        """Initialize monitor error message.

        Args:
            error: Error description
            recoverable: Whether the error is recoverable (can retry)
        """
        super().__init__()
        self.error = error
        self.recoverable = recoverable
