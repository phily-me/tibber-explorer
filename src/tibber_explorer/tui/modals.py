"""Modal dialogs for TUI selection."""

import logging

from textual.app import ComposeResult
from textual.containers import Container, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Label, Static

from tibber_explorer.client import TibberAPIClient
from tibber_explorer.models import Device, Home
from tibber_explorer.persistence import Database

logger = logging.getLogger(__name__)


class HomeSelectorModal(ModalScreen[set[str]]):
    """Modal for selecting homes to monitor."""

    def __init__(
        self,
        api: TibberAPIClient,
        selected: set[str],
        **kwargs,
    ):
        """Initialize home selector modal.

        Args:
            api: Tibber API client to fetch homes
            selected: Currently selected home IDs
            **kwargs: Additional screen arguments
        """
        super().__init__(**kwargs)
        self.api = api
        self.selected = selected
        self.homes: list[Home] = []
        self.checkboxes: dict[str, Checkbox] = {}

    def compose(self) -> ComposeResult:
        """Compose modal layout.

        Yields:
            Widget instances for modal layout
        """
        with Container(id="home-selector-modal"):
            yield Label("[bold cyan]Select Homes to Monitor[/bold cyan]", id="modal-title")

            # Fetch homes
            try:
                self.homes = self.api.get_homes()
            except Exception as e:
                logger.error(f"Failed to fetch homes: {e}")
                yield Static(f"[red]Error: {e}[/red]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            if not self.homes:
                yield Static("[yellow]No homes found[/yellow]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            # Create checkboxes for each home
            with VerticalScroll(id="homes-list"):
                for home in self.homes:
                    checkbox = Checkbox(
                        f"{home.name} [dim]({home.id[:8]}...)[/dim]",
                        value=home.id in self.selected,
                        id=f"home_{home.id}",
                    )
                    self.checkboxes[home.id] = checkbox
                    yield checkbox

            # Buttons
            with Container(id="modal-buttons"):
                yield Button("OK", variant="primary", id="ok")
                yield Button("Cancel", variant="default", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press.

        Args:
            event: Button pressed event
        """
        if event.button.id == "ok":
            # Collect selected home IDs
            selected = {
                home_id for home_id, checkbox in self.checkboxes.items() if checkbox.value
            }
            self.dismiss(selected)
        else:
            # Cancel - return original selection
            self.dismiss(self.selected)


class DeviceSelectorModal(ModalScreen[set[str]]):
    """Modal for selecting devices to monitor."""

    def __init__(
        self,
        api: TibberAPIClient,
        selected_homes: set[str],
        selected_devices: set[str],
        **kwargs,
    ):
        """Initialize device selector modal.

        Args:
            api: Tibber API client to fetch devices
            selected_homes: Currently selected home IDs
            selected_devices: Currently selected device IDs
            **kwargs: Additional screen arguments
        """
        super().__init__(**kwargs)
        self.api = api
        self.selected_homes = selected_homes
        self.selected_devices = selected_devices
        self.devices_by_home: dict[str, list[Device]] = {}
        self.checkboxes: dict[str, Checkbox] = {}

    def compose(self) -> ComposeResult:
        """Compose modal layout.

        Yields:
            Widget instances for modal layout
        """
        with Container(id="device-selector-modal"):
            yield Label(
                "[bold cyan]Select Devices to Monitor[/bold cyan]", id="modal-title"
            )

            # Fetch devices for selected homes
            try:
                for home_id in self.selected_homes:
                    devices = self.api.get_devices(home_id)
                    if devices:
                        self.devices_by_home[home_id] = devices
            except Exception as e:
                logger.error(f"Failed to fetch devices: {e}")
                yield Static(f"[red]Error: {e}[/red]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            if not self.devices_by_home:
                yield Static("[yellow]No devices found in selected homes[/yellow]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            # Create checkboxes grouped by home
            with VerticalScroll(id="devices-list"):
                for home_id, devices in self.devices_by_home.items():
                    # Home header
                    yield Label(f"\n[bold]{home_id[:8]}...[/bold]")

                    # Device checkboxes
                    for device in devices:
                        # Use home_id + device_id for unique widget ID
                        # But track by device_id only in checkboxes dict
                        checkbox = Checkbox(
                            f"  {device.name} [dim]({device.id[:8]}...)[/dim]",
                            value=device.id in self.selected_devices,
                            id=f"device_{home_id}_{device.id}",
                        )
                        self.checkboxes[device.id] = checkbox
                        yield checkbox

            # Buttons
            with Container(id="modal-buttons"):
                yield Button("All", variant="default", id="select-all")
                yield Button("None", variant="default", id="select-none")
                yield Button("OK", variant="primary", id="ok")
                yield Button("Cancel", variant="default", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press.

        Args:
            event: Button pressed event
        """
        if event.button.id == "ok":
            # Collect selected device IDs
            selected = {
                device_id for device_id, checkbox in self.checkboxes.items() if checkbox.value
            }
            self.dismiss(selected)
        elif event.button.id == "select-all":
            # Select all devices
            for checkbox in self.checkboxes.values():
                checkbox.value = True
        elif event.button.id == "select-none":
            # Deselect all devices
            for checkbox in self.checkboxes.values():
                checkbox.value = False
        else:
            # Cancel - return original selection
            self.dismiss(self.selected_devices)


class MetricSelectorModal(ModalScreen[set[str]]):
    """Modal for selecting metrics to display."""

    def __init__(
        self,
        database: Database,
        selected_devices: set[str],
        selected_metrics: set[str],
        **kwargs,
    ):
        """Initialize metric selector modal.

        Args:
            database: Database to query for available metrics
            selected_devices: Currently selected device IDs
            selected_metrics: Currently selected metric names
            **kwargs: Additional screen arguments
        """
        super().__init__(**kwargs)
        self.database = database
        self.selected_devices = selected_devices
        self.selected_metrics = selected_metrics
        self.available_metrics: set[str] = set()
        self.checkboxes: dict[str, Checkbox] = {}

    def compose(self) -> ComposeResult:
        """Compose modal layout.

        Yields:
            Widget instances for modal layout
        """
        with Container(id="metric-selector-modal"):
            yield Label(
                "[bold cyan]Select Metrics to Display[/bold cyan]", id="modal-title"
            )

            # Discover available metrics from measurements
            try:
                if self.selected_devices:
                    for device_id in self.selected_devices:
                        measurements = self.database.get_measurements(device_id=device_id)
                        for m in measurements:
                            self.available_metrics.update(m.values.keys())
                else:
                    # If no devices selected, show all metrics from all measurements
                    # This is less efficient but provides full coverage
                    yield Static(
                        "[yellow]No devices selected. Showing all available metrics.[/yellow]"
                    )
            except Exception as e:
                logger.error(f"Failed to discover metrics: {e}")
                yield Static(f"[red]Error: {e}[/red]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            if not self.available_metrics:
                yield Static("[yellow]No metrics found. Try monitoring devices first.[/yellow]")
                with Container(id="modal-buttons"):
                    yield Button("Close", variant="primary", id="cancel")
                return

            # Create checkboxes for each metric
            with VerticalScroll(id="metrics-list"):
                for metric in sorted(self.available_metrics):
                    # Sanitize metric name for use as widget ID
                    # Replace dots and other invalid characters with underscores
                    safe_id = metric.replace(".", "_").replace("/", "_")
                    checkbox = Checkbox(
                        metric,
                        value=metric in self.selected_metrics,
                        id=f"metric_{safe_id}",
                    )
                    self.checkboxes[metric] = checkbox
                    yield checkbox

            # Buttons
            with Container(id="modal-buttons"):
                yield Button("All", variant="default", id="select-all")
                yield Button("None", variant="default", id="select-none")
                yield Button("OK", variant="primary", id="ok")
                yield Button("Cancel", variant="default", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press.

        Args:
            event: Button pressed event
        """
        if event.button.id == "ok":
            # Collect selected metrics
            selected = {
                metric for metric, checkbox in self.checkboxes.items() if checkbox.value
            }
            self.dismiss(selected)
        elif event.button.id == "select-all":
            # Select all metrics
            for checkbox in self.checkboxes.values():
                checkbox.value = True
        elif event.button.id == "select-none":
            # Deselect all metrics
            for checkbox in self.checkboxes.values():
                checkbox.value = False
        else:
            # Cancel - return original selection
            self.dismiss(self.selected_metrics)
