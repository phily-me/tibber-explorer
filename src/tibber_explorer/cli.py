"""Command-line interface for Tibber Explorer."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import click
from rich.table import Table

from tibber_explorer.auth import OAuthClient, TokenManager
from tibber_explorer.cli_utils import (
    console,
    start_oauth_flow,
    resolve_home,
    resolve_device,
    resolve_metric,
    ValidationError,
)
from tibber_explorer.client import TibberAPIClient
from tibber_explorer.config import TibberConfig, get_cache_dir, get_data_dir
from tibber_explorer.persistence import Database

# Initialize console
# Note: console is imported from cli_utils but we ensure it's available


@dataclass
class AppContext:
    """Shared application context."""

    config: TibberConfig
    token_manager: TokenManager
    oauth_client: OAuthClient
    api_client: TibberAPIClient | None
    database: Database
    data_dir: Path
    cache_dir: Path

    @classmethod
    def create(cls) -> "AppContext":
        """Initialize context with lazy loading."""
        config = TibberConfig()
        data_dir = get_data_dir()
        cache_dir = get_cache_dir()

        token_file = cache_dir / "token.json"
        token_manager = TokenManager(token_file)
        oauth_client = OAuthClient(config, token_manager)

        db_path = data_dir / "tibber.db"
        database = Database(db_path)
        database.initialize()

        # API client is None until token is available
        api_client = None

        return cls(
            config=config,
            token_manager=token_manager,
            oauth_client=oauth_client,
            api_client=api_client,
            database=database,
            data_dir=data_dir,
            cache_dir=cache_dir,
        )

    def get_api_client(self) -> TibberAPIClient:
        """Get or create API client (requires valid token)."""
        if self.api_client is None:
            self.api_client = TibberAPIClient(self.oauth_client)
        return self.api_client


@click.group()
@click.pass_context
def cli(ctx):
    """Tibber Explorer - CLI for Tibber Data API.

    Manage your Tibber devices, monitor energy consumption, and visualize data.
    """
    ctx.obj = AppContext.create()


# ============================================================================
# CONFIG COMMANDS
# ============================================================================


@cli.group()
def config():
    """Configuration commands."""
    pass


@config.command("show")
@click.pass_obj
def config_show(ctx: AppContext):
    """Show current configuration."""
    table = Table(title="Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="green")

    # Show partial client ID for security
    client_id_display = (
        ctx.config.client_id[:10] + "..."
        if len(ctx.config.client_id) > 10
        else ctx.config.client_id
    )
    table.add_row("Client ID", client_id_display)
    table.add_row("Redirect URI", ctx.config.redirect_uri)
    table.add_row("API Base URL", ctx.config.api_base_url)

    console.print(table)


@config.command("info")
@click.pass_obj
def config_info(ctx: AppContext):
    """Show system information."""
    table = Table(title="System Information")
    table.add_column("Item", style="cyan")
    table.add_column("Path", style="green")

    # Use absolute paths for clarity
    data_dir = Path(ctx.data_dir).resolve()
    cache_dir = Path(ctx.cache_dir).resolve()
    db_path = (data_dir / "tibber.db").resolve()
    token_path = (cache_dir / "token.json").resolve()

    table.add_row("Data Directory", str(data_dir))
    table.add_row("Cache Directory", str(cache_dir))
    table.add_row("Database", str(db_path))
    table.add_row("Token File", str(token_path))

    console.print(table)


# ============================================================================
# AUTH COMMANDS
# ============================================================================


@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("login")
@click.pass_obj
def auth_login(ctx: AppContext):
    """Authenticate with Tibber API."""
    from tibber_explorer.cli_formatting import formatter

    # Check if already authenticated
    token_data = ctx.token_manager.load_token()
    if token_data and not ctx.token_manager.is_token_expired(token_data):
        formatter.warning("Already authenticated")
        if not click.confirm("Re-authenticate?"):
            return

    try:
        # Start OAuth flow
        code, state = start_oauth_flow(ctx.oauth_client)

        # Exchange for token
        token_data = ctx.oauth_client.exchange_code_for_token(code, state)

        formatter.success("Authentication successful!")
    except Exception as e:
        formatter.error(
            f"Authentication failed: {e}",
            hint="Check your client credentials and try again"
        )
        raise click.Abort()


@auth.command("status")
@click.pass_obj
def auth_status(ctx: AppContext):
    """Show authentication status."""
    from tibber_explorer.cli_formatting import formatter

    token_data = ctx.token_manager.load_token()

    if not token_data:
        formatter.error("Not authenticated")
        formatter.info("Run 'tibber-explorer auth login' to authenticate")
        return

    expired = ctx.token_manager.is_token_expired(token_data)
    expires_at = datetime.fromtimestamp(token_data["expires_at"])

    if expired:
        console.print("Status: [red]Expired[/red]")
        console.print(f"Expires: {expires_at}")
        formatter.warning(
            "Token expired",
            action="It will be automatically refreshed on next API call"
        )
    else:
        console.print("Status: [green]Valid[/green]")
        console.print(f"Expires: {expires_at}")


@auth.command("logout")
@click.pass_obj
def auth_logout(ctx: AppContext):
    """Remove authentication token."""
    from tibber_explorer.cli_formatting import formatter

    if ctx.token_manager.token_file.exists():
        ctx.token_manager.token_file.unlink()
        formatter.success("Logged out successfully")
    else:
        formatter.warning("Not logged in")


@auth.command("refresh")
@click.pass_obj
def auth_refresh(ctx: AppContext):
    """Force token refresh."""
    from tibber_explorer.cli_formatting import formatter

    token_data = ctx.token_manager.load_token()

    if not token_data:
        formatter.error("Not authenticated")
        raise click.Abort()

    try:
        refresh_token = token_data.get("refresh_token")
        if not refresh_token:
            formatter.error("No refresh token available")
            raise click.Abort()

        ctx.oauth_client.refresh_access_token(refresh_token)
        formatter.success("Token refreshed successfully")
    except Exception as e:
        formatter.error(
            f"Refresh failed: {e}",
            hint="Try logging in again with 'tibber-explorer auth login'"
        )
        raise click.Abort()


# ============================================================================
# HOMES COMMANDS
# ============================================================================


@cli.group()
def homes():
    """Home management commands."""
    pass


@homes.command("list")
@click.option("--full-id", "-f", is_flag=True, help="Display full home IDs")
@click.pass_obj
def homes_list(ctx: AppContext, full_id: bool):
    """List all Tibber homes."""
    try:
        api = ctx.get_api_client()
        homes = api.get_homes()

        if not homes:
            from tibber_explorer.cli_formatting import formatter
            formatter.warning("No homes found", action="Check your Tibber account access")
            return

        if full_id:
            # Display full IDs, one per line
            from tibber_explorer.cli_formatting import formatter
            formatter.info(f"Found {len(homes)} home(s):")
            for home in homes:
                console.print(f"  [cyan]{home.name}[/cyan]: {home.id}")
        else:
            # Standard table view with truncated IDs
            table = Table(title=f"Tibber Homes ({len(homes)})")
            table.add_column("Name", style="cyan")
            table.add_column("ID", style="dim")

            for home in homes:
                # Truncate ID for better readability
                display_id = home.id if len(home.id) <= 20 else f"{home.id[:20]}..."
                table.add_row(home.name, display_id)

            console.print(table)

    except Exception as e:
        from tibber_explorer.cli_formatting import formatter
        formatter.error(f"Error fetching homes: {e}")
        raise click.Abort()


# ============================================================================
# DEVICES COMMANDS
# ============================================================================


@cli.group()
def devices():
    """Device management commands."""
    pass


@devices.command("list")
@click.argument("home_id", required=False)
@click.option("--all", "-a", is_flag=True, help="Show devices from all homes")
@click.option("--full-id", "-f", is_flag=True, help="Display full device IDs (one per line)")
@click.pass_obj
def devices_list(ctx: AppContext, home_id: str | None, all: bool, full_id: bool):
    """List devices for a specific home or all homes.

    HOME_ID: The ID of the home (use 'homes list' to get IDs)
    """
    try:
        api = ctx.get_api_client()

        if all:
            # Fetch devices from all homes
            homes = api.get_homes()

            if not homes:
                console.print("[yellow]No homes found[/yellow]")
                return

            all_devices = []
            for home in homes:
                devices = api.get_devices(home.id)
                for device in devices:
                    all_devices.append((home, device))

            if not all_devices:
                console.print("[yellow]No devices found across all homes[/yellow]")
                return

            if full_id:
                # Display with full IDs, one per line
                console.print(f"[bold]All Devices ({len(all_devices)})[/bold]\n")
                for home, device in all_devices:
                    console.print(f"[yellow]{home.name}[/yellow] / [cyan]{device.name}[/cyan]")
                    console.print(f"  Brand: {device.brand}, Model: {device.model}")
                    console.print(f"  ID: [dim]{device.id}[/dim]\n")
            else:
                table = Table(title=f"All Devices ({len(all_devices)})", expand=True)
                table.add_column("Home", style="yellow", min_width=10)
                table.add_column("Name", style="cyan", min_width=12)
                table.add_column("Brand", style="green", min_width=8)
                table.add_column("Model", style="green", min_width=8)
                table.add_column("ID", style="dim")

                for home, device in all_devices:
                    table.add_row(home.name, device.name, device.brand, device.model, device.id)

                console.print(table)

        else:
            # Single home mode
            if not home_id:
                console.print("[red]✗ HOME_ID required (or use --all flag)[/red]")
                console.print("[yellow]Usage: tibber-explorer devices list <HOME_ID>[/yellow]")
                console.print("[yellow]   or: tibber-explorer devices list --all[/yellow]")
                raise click.Abort()

            # Resolve home by name or ID (smart resolution)
            try:
                home = resolve_home(home_id, api)
            except ValidationError as e:
                console.print(f"[red]✗ {e}[/red]")
                raise click.Abort()

            devices = api.get_devices(home.id)

            if not devices:
                console.print(f"[yellow]No devices found for home: {home.name}[/yellow]")
                return

            if full_id:
                # Display with full IDs, one per line
                console.print(f"[bold]Devices for {home.name} ({len(devices)})[/bold]\n")
                for device in devices:
                    console.print(f"[cyan]{device.name}[/cyan]")
                    console.print(f"  Brand: {device.brand}, Model: {device.model}")
                    console.print(f"  ID: [dim]{device.id}[/dim]\n")
            else:
                table = Table(title=f"Devices for {home.name} ({len(devices)})", expand=True)
                table.add_column("Name", style="cyan", min_width=12)
                table.add_column("Brand", style="green", min_width=8)
                table.add_column("Model", style="green", min_width=8)
                table.add_column("ID", style="dim")

                for device in devices:
                    table.add_row(device.name, device.brand, device.model, device.id)

                console.print(table)

    except Exception as e:
        console.print(f"[red]✗ Error fetching devices: {e}[/red]")
        raise click.Abort()


# ============================================================================
# DATA COMMANDS
# ============================================================================


@cli.group()
def data():
    """Historical data commands."""
    pass


@data.command("export")
@click.argument("device_id")
@click.option("--home-id", "-h", required=True, help="Home name, ID, or ID prefix")
@click.option(
    "--format", "-f", type=click.Choice(["csv", "json"]), default="csv", help="Export format"
)
@click.option(
    "--output", "-o", type=click.Path(), help="Output file path (default: device_<id>.<format>)"
)
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", "-e", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def data_export(
    ctx: AppContext,
    device_id: str,
    home_id: str,
    format: str,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """Export device measurements to CSV or JSON.

    DEVICE_ID: Device name, ID, or ID prefix
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import MeasurementExporter

    try:
        # Smart resolution for home and device
        api = ctx.get_api_client()

        # Resolve home by name or ID
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Resolve device by name or ID (within home context)
        try:
            device = resolve_device(device_id, api, home_id=home.id)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Fetch measurements from database
        measurements = ctx.database.get_measurements(
            device_id=device.id,  # Use resolved device ID
            start_time=start,
            end_time=end,
        )

        if not measurements:
            formatter.warning(
                f"No measurements found for device: {device.name}",
                action="Try monitoring the device first with 'tibber-explorer monitor start'"
            )
            return

        # Determine output path
        if not output:
            output = f"device_{device.id[:8]}.{format}"

        output_path = Path(output).resolve()

        # Export data
        exporter = MeasurementExporter()

        if format == "csv":
            exporter.export_to_csv_file(measurements, device, output_path)
        else:  # json
            exporter.export_to_json_file(measurements, device, output_path)

        # Get file size for display
        file_size = output_path.stat().st_size if output_path.exists() else None

        # Display success with file info
        formatter.success(f"Exported {len(measurements)} measurements")
        formatter.file_info(output_path, size=file_size, records=len(measurements))

    except Exception as e:
        formatter.error(f"Error exporting data: {e}")
        raise click.Abort()


# ============================================================================
# MONITOR COMMANDS
# ============================================================================


@cli.group()
def monitor():
    """Device monitoring commands."""
    pass


@monitor.command("start")
@click.argument("home_id")
@click.option("--device-id", "-d", help="Monitor specific device by name, ID, or ID prefix (default: all devices)")
@click.option(
    "--min-interval", type=int, default=60, help="Minimum poll interval in seconds (default: 60)"
)
@click.option(
    "--max-interval",
    type=int,
    default=3600,
    help="Maximum poll interval in seconds (default: 3600)",
)
@click.option("--verbose", "-v", is_flag=True, help="Show detailed logging")
@click.pass_obj
def monitor_start(
    ctx: AppContext,
    home_id: str,
    device_id: str | None,
    min_interval: int,
    max_interval: int,
    verbose: bool,
):
    """Start real-time monitoring of devices.

    HOME_ID: Home name, ID, or ID prefix
    """
    import logging
    import signal

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig

    # Configure logging
    log_level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s - %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        # Smart resolution for home and device
        api = ctx.get_api_client()

        # Resolve home by name or ID
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        if device_id:
            # Monitor single device - resolve by name or ID
            try:
                device = resolve_device(device_id, api, home_id=home.id)
                devices = [device]
            except ValidationError as e:
                formatter.error(str(e))
                raise click.Abort()
        else:
            # Monitor all devices in home
            devices = api.get_devices(home.id)

            if not devices:
                formatter.warning(
                    f"No devices found in home: {home.name}",
                    action="Check that devices are connected to your Tibber account"
                )
                return

        # Save devices to database
        ctx.database.save_home(home)

        for device in devices:
            ctx.database.save_device(home.id, device)

        # Create monitor
        config = MonitorConfig(
            min_poll_interval=min_interval,
            max_poll_interval=max_interval,
        )
        monitor = DeviceMonitor(api, ctx.database, config)

        # Setup graceful shutdown
        def signal_handler(sig, frame):
            formatter.warning("Stopping monitor...")
            monitor.stop()

        signal.signal(signal.SIGINT, signal_handler)

        # Start monitoring
        formatter.success(f"Starting monitoring for {len(devices)} device(s)")
        formatter.info(f"Min interval: {min_interval}s, Max interval: {max_interval}s")
        formatter.info("Press Ctrl+C to stop\n")

        for device in devices:
            console.print(f"  - {device.name} ({device.id})")

        console.print()

        # Run monitor loop
        monitor.monitor_devices(home.id, devices)

        formatter.success("Monitoring stopped")

    except Exception as e:
        formatter.error(f"Error starting monitor: {e}")
        raise click.Abort()


# ============================================================================
# VIZ COMMANDS
# ============================================================================


@cli.group()
def viz():
    """Visualization commands."""
    pass


@viz.command("plot")
@click.argument("device_id")
@click.argument("metric")
@click.option("--home-id", "-h", required=True, help="Home name, ID, or ID prefix")
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output HTML file (default: plot_<device>_<metric>.html)",
)
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", "-e", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def viz_plot(
    ctx: AppContext,
    device_id: str,
    metric: str,
    home_id: str,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """Create time-series plot for a device metric.

    DEVICE_ID: Device name, ID, or ID prefix
    METRIC: Metric name or prefix (e.g., 'temp' for 'temperature')
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import Visualizer

    try:
        # Smart resolution for home and device
        api = ctx.get_api_client()

        # Resolve home by name or ID
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Resolve device by name or ID (within home context)
        try:
            device = resolve_device(device_id, api, home_id=home.id)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Fetch measurements from database
        measurements = ctx.database.get_measurements(
            device_id=device.id,  # Use resolved device ID
            start_time=start,
            end_time=end,
        )

        if not measurements:
            formatter.warning(
                f"No measurements found for device: {device.name}",
                action="Try monitoring the device first with 'tibber-explorer monitor start'"
            )
            return

        # Get available metrics from measurements
        all_metrics = set()
        for m in measurements:
            all_metrics.update(m.values.keys())
        available_metrics = sorted(all_metrics)

        # Resolve metric by name or prefix
        try:
            resolved_metric = resolve_metric(metric, available_metrics)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Determine output path
        if not output:
            output = f"plot_{device.id[:8]}_{resolved_metric}.html"

        output_path = Path(output).resolve()

        # Create visualization
        visualizer = Visualizer()
        fig = visualizer.create_time_series_plot(measurements, device, resolved_metric)
        visualizer.save_plot(fig, output_path)

        # Get file size for display
        file_size = output_path.stat().st_size if output_path.exists() else None

        # Display success with file info
        formatter.success(f"Created plot for {device.name} - {resolved_metric}")
        formatter.file_info(output_path, size=file_size)
        formatter.info("Open the file in a browser to view the interactive plot")

    except Exception as e:
        formatter.error(f"Error creating plot: {e}")
        raise click.Abort()


@viz.command("multi")
@click.argument("device_id")
@click.option("--home-id", "-h", required=True, help="Home name, ID, or ID prefix")
@click.option("--metrics", "-m", required=True, help="Comma-separated list of metric names or prefixes")
@click.option(
    "--output", "-o", type=click.Path(), help="Output HTML file (default: plot_<device>_multi.html)"
)
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", "-e", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def viz_multi(
    ctx: AppContext,
    device_id: str,
    home_id: str,
    metrics: str,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """Create multi-metric plot for a device.

    DEVICE_ID: Device name, ID, or ID prefix
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import Visualizer

    try:
        # Smart resolution for home and device
        api = ctx.get_api_client()

        # Resolve home by name or ID
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Resolve device by name or ID
        try:
            device = resolve_device(device_id, api, home_id=home.id)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Fetch measurements from database
        measurements = ctx.database.get_measurements(
            device_id=device.id,
            start_time=start,
            end_time=end,
        )

        if not measurements:
            formatter.warning(
                f"No measurements found for device: {device.name}",
                action="Try monitoring the device first with 'tibber-explorer monitor start'"
            )
            return

        # Get available metrics from measurements
        all_metrics = set()
        for m in measurements:
            all_metrics.update(m.values.keys())
        available_metrics = sorted(all_metrics)

        # Parse and resolve metrics
        input_metrics = [m.strip() for m in metrics.split(",")]
        resolved_metrics = []
        for metric in input_metrics:
            try:
                resolved_metric = resolve_metric(metric, available_metrics)
                resolved_metrics.append(resolved_metric)
            except ValidationError as e:
                formatter.error(str(e))
                raise click.Abort()

        # Determine output path
        if not output:
            output = f"plot_{device.id[:8]}_multi.html"

        output_path = Path(output).resolve()

        # Create visualization
        visualizer = Visualizer()
        fig = visualizer.create_multi_metric_plot(measurements, device, resolved_metrics)
        visualizer.save_plot(fig, output_path)

        # Get file size for display
        file_size = output_path.stat().st_size if output_path.exists() else None

        # Display success with file info
        formatter.success(f"Created multi-metric plot for {device.name}")
        formatter.file_info(output_path, size=file_size)
        formatter.info("Open the file in a browser to view the interactive plot")

    except Exception as e:
        formatter.error(f"Error creating plot: {e}")
        raise click.Abort()


@viz.command("stats")
@click.argument("device_id")
@click.option("--home-id", "-h", required=True, help="Home name, ID, or ID prefix")
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", "-e", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def viz_stats(
    ctx: AppContext,
    device_id: str,
    home_id: str,
    start: datetime | None,
    end: datetime | None,
):
    """Show statistics for device measurements.

    DEVICE_ID: Device name, ID, or ID prefix
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import calculate_statistics

    try:
        # Smart resolution for home and device
        api = ctx.get_api_client()

        # Resolve home by name or ID
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Resolve device by name or ID
        try:
            device = resolve_device(device_id, api, home_id=home.id)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        # Fetch measurements from database
        measurements = ctx.database.get_measurements(
            device_id=device.id,
            start_time=start,
            end_time=end,
        )

        if not measurements:
            formatter.warning(
                f"No measurements found for device: {device.name}",
                action="Try monitoring the device first with 'tibber-explorer monitor start'"
            )
            return

        # Get all available metrics
        all_metrics = set()
        for m in measurements:
            all_metrics.update(m.values.keys())

        # Calculate statistics for each metric
        table = Table(title=f"Statistics - {device.name}")
        table.add_column("Metric", style="cyan")
        table.add_column("Count", style="green")
        table.add_column("Min", style="yellow")
        table.add_column("Max", style="yellow")
        table.add_column("Avg", style="blue")
        table.add_column("Median", style="magenta")

        for metric in sorted(all_metrics):
            stats = calculate_statistics(measurements, metric)
            if stats:
                table.add_row(
                    stats.metric_name,
                    str(stats.count),
                    f"{stats.min_value:.2f}",
                    f"{stats.max_value:.2f}",
                    f"{stats.avg_value:.2f}",
                    f"{stats.median_value:.2f}",
                )

        console.print(table)

    except Exception as e:
        formatter.error(f"Error calculating statistics: {e}")
        raise click.Abort()


if __name__ == "__main__":
    cli()
