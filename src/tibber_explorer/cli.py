"""Command-line interface for Tibber Explorer."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import click
from rich.table import Table

from tibber_explorer.auth import OAuthClient, TokenManager
from tibber_explorer.cli_utils import (
    ValidationError,
    console,
    resolve_device,
    resolve_home,
    resolve_metric,
    start_oauth_flow,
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
# MONITOR COMMAND
# ============================================================================


@cli.command()
@click.argument("home_id", required=False)
@click.option("--all", "-a", is_flag=True, help="Monitor all devices across all homes")
@click.option(
    "--device-id",
    "-d",
    help="Monitor specific device by name, ID, or ID prefix (default: all devices)",
)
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
@click.option("--watch", "-w", is_flag=True, help="Show live terminal display")
@click.pass_obj
def monitor(
    ctx: AppContext,
    home_id: str | None,
    all: bool,
    device_id: str | None,
    min_interval: int,
    max_interval: int,
    verbose: bool,
    watch: bool,
):
    """Monitor devices in real-time.

    HOME_ID: Home name, ID, or ID prefix (optional if --all is used)
    """
    import logging
    import signal
    import threading

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig

    # Validation: must provide either home_id or --all, but not both
    if all and home_id:
        formatter.error("Cannot use both HOME_ID and --all flag")
        raise click.Abort()

    if not all and not home_id:
        formatter.error("Must provide either HOME_ID or --all flag")
        raise click.Abort()

    if all and device_id:
        formatter.error("Cannot use --device-id with --all flag")
        raise click.Abort()

    # Configure logging
    log_level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s - %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        api = ctx.get_api_client()

        # Collect homes and devices based on flags
        if all:
            # Monitor all devices across all homes
            homes = api.get_homes()

            if not homes:
                formatter.warning(
                    "No homes found",
                    action="Check that your Tibber account has homes configured",
                )
                return

            # Collect all devices from all homes
            homes_with_devices = []
            total_devices = 0

            for home in homes:
                devices = api.get_devices(home.id)
                if devices:
                    homes_with_devices.append((home, devices))
                    total_devices += len(devices)

            if not homes_with_devices:
                formatter.warning(
                    "No devices found in any home",
                    action="Check that devices are connected to your Tibber account",
                )
                return

        else:
            # Monitor devices in specific home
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
                        action="Check that devices are connected to your Tibber account",
                    )
                    return

            homes_with_devices = [(home, devices)]
            total_devices = len(devices)

        # Save homes and devices to database
        for home, devices in homes_with_devices:
            ctx.database.save_home(home)
            for device in devices:
                ctx.database.save_device(home.id, device)

        # Create monitor config
        config = MonitorConfig(
            min_poll_interval=min_interval,
            max_poll_interval=max_interval,
        )

        # For --all flag with --watch, we don't support live display yet
        if all and watch:
            formatter.warning(
                "Live display (--watch) is not yet supported with --all flag",
                action="Use --all without --watch for now",
            )
            return

        if watch:
            # Watch mode - live display (single home only)
            from tibber_explorer.display import MonitorDisplay

            home, devices = homes_with_devices[0]

            display = MonitorDisplay(devices, console)
            monitor = DeviceMonitor(
                api, ctx.database, config, display_callback=display.update_device_data
            )

            # Setup graceful shutdown
            def signal_handler(sig, frame):
                formatter.warning("Stopping monitor...")
                monitor.stop()
                display.stop()

            signal.signal(signal.SIGINT, signal_handler)

            # Start display and monitoring
            formatter.success(f"Starting live monitoring for {len(devices)} device(s)")
            formatter.info(f"Min interval: {min_interval}s, Max interval: {max_interval}s")
            formatter.info("Press Ctrl+C to stop\n")

            with display.start():
                monitor.monitor_devices(home.id, devices)

            formatter.success("Monitoring stopped")

        elif len(homes_with_devices) == 1:
            # Single home monitoring - simple case
            home, devices = homes_with_devices[0]

            monitor = DeviceMonitor(api, ctx.database, config)

            # Setup graceful shutdown
            def signal_handler(sig, frame):
                formatter.warning("Stopping monitor...")
                monitor.stop()

            signal.signal(signal.SIGINT, signal_handler)

            # Start monitoring
            formatter.success(f"Starting monitoring for {len(devices)} device(s)")
            formatter.info(f"Home: {home.name}")
            formatter.info(f"Min interval: {min_interval}s, Max interval: {max_interval}s")
            formatter.info("Press Ctrl+C to stop\n")

            for device in devices:
                console.print(f"  - {device.name} ({device.id})")

            console.print()

            # Run monitor loop
            monitor.monitor_devices(home.id, devices)

            formatter.success("Monitoring stopped")

        else:
            # Multiple homes - use threading
            monitors = []
            threads = []

            # Create a monitor for each home (with separate DB connection per thread)
            for home, devices in homes_with_devices:
                # Note: We'll create the monitor inside the thread to avoid SQLite threading issues
                def monitor_home(h, devs, db_path, api_client, cfg):
                    try:
                        # Create thread-local database connection
                        thread_db = Database(db_path)
                        thread_db.initialize()

                        # Create monitor with thread-local database
                        mon = DeviceMonitor(api_client, thread_db, cfg)
                        monitors.append(mon)

                        mon.monitor_devices(h.id, devs)
                    except Exception as e:
                        logging.error(f"Error monitoring home {h.name}: {e}")

                thread = threading.Thread(
                    target=monitor_home,
                    args=(home, devices, ctx.database.db_path, api, config),
                    daemon=True,
                )
                threads.append(thread)

            # Setup graceful shutdown for all monitors
            def signal_handler(sig, frame):
                formatter.warning("Stopping all monitors...")
                for monitor in monitors:
                    monitor.stop()

            signal.signal(signal.SIGINT, signal_handler)

            # Start monitoring
            formatter.success(
                f"Starting monitoring for {total_devices} device(s) "
                f"across {len(homes_with_devices)} home(s)"
            )
            formatter.info(f"Min interval: {min_interval}s, Max interval: {max_interval}s")
            formatter.info("Press Ctrl+C to stop\n")

            for home, devices in homes_with_devices:
                console.print(f"[bold]{home.name}[/bold]:")
                for device in devices:
                    console.print(f"  - {device.name} ({device.id})")

            console.print()

            # Start all threads
            for thread in threads:
                thread.start()

            # Wait for all threads (they run until stopped)
            try:
                for thread in threads:
                    thread.join()
            except KeyboardInterrupt:
                pass

            formatter.success("Monitoring stopped")

    except Exception as e:
        formatter.error(f"Error starting monitor: {e}")
        raise click.Abort()


# ============================================================================
# STATS COMMANDS
# ============================================================================


@cli.group()
def stats():
    """Statistics commands."""
    pass


@stats.command("show")
@click.argument("device_id", required=False)
@click.option("--home-id", "-h", required=True, help="Home name, ID, or ID prefix")
@click.option("--all", "-a", is_flag=True, help="Show stats for all devices")
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", "-e", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def stats_show(
    ctx: AppContext,
    device_id: str | None,
    home_id: str,
    all: bool,
    start: datetime | None,
    end: datetime | None,
):
    """Show statistics for device measurements.

    DEVICE_ID: Device name, ID, or ID prefix (required unless --all is used)
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import calculate_statistics

    # Validation: require either device_id OR --all
    if all and device_id:
        formatter.error(
            "Cannot specify both DEVICE_ID and --all flag",
            hint="Use either 'stats show <device> -h <home>' OR 'stats show --all -h <home>'",
        )
        raise click.Abort()

    if not all and not device_id:
        formatter.error(
            "Either DEVICE_ID or --all flag is required",
            hint="Usage: 'stats show <device> -h <home>' OR 'stats show --all -h <home>'",
        )
        raise click.Abort()

    try:
        # Smart resolution for home
        api = ctx.get_api_client()

        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        if all:
            # Show stats for all devices in home
            devices = api.get_devices(home.id)

            if not devices:
                formatter.warning(
                    f"No devices found in home: {home.name}",
                    action="Check that devices are connected to your Tibber account",
                )
                return

            # Create separate table for each device
            for i, device in enumerate(devices):
                if i > 0:
                    console.print()  # Add spacing between tables

                measurements = ctx.database.get_measurements(
                    device_id=device.id,
                    start_time=start,
                    end_time=end,
                )

                if not measurements:
                    formatter.warning(f"No measurements found for device: {device.name}")
                    continue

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

        else:
            # Show stats for single device
            assert device_id is not None  # Validation ensures this

            try:
                device = resolve_device(device_id, api, home_id=home.id)
            except ValidationError as e:
                formatter.error(str(e))
                raise click.Abort()

            measurements = ctx.database.get_measurements(
                device_id=device.id,
                start_time=start,
                end_time=end,
            )

            if not measurements:
                formatter.warning(
                    f"No measurements found for device: {device.name}",
                    action="Try monitoring the device first with 'tibber-explorer monitor start'",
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


# ============================================================================
# VIZ COMMANDS
# ============================================================================


@cli.group()
def viz():
    """Visualization commands."""
    pass


@viz.command("plot")
@click.argument("device_id", required=False)
@click.argument("metric", required=False)
@click.option("--home-id", "-h", help="Home name, ID, or ID prefix")
@click.option(
    "--all",
    "-a",
    "all_metric",
    help="Plot this metric for all devices across all homes (e.g., --all battery.level)",
)
@click.option("--metrics", "-m", help="Comma-separated list of metrics (alternative to METRIC)")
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
    device_id: str | None,
    metric: str | None,
    home_id: str | None,
    all_metric: str | None,
    metrics: str | None,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """Create time-series plot for device metrics.

    DEVICE_ID: Device name, ID, or ID prefix (optional if --all is used)
    METRIC: Single metric name or prefix (use --metrics for multiple)

    Examples:
      Single device: viz plot <device> <metric> -h <home>
      Multiple metrics: viz plot <device> --metrics m1,m2 -h <home>
      All devices comparison: viz plot --all <metric>
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import Visualizer

    # Validation: check flag combinations
    if all_metric and device_id:
        formatter.error("Cannot use both DEVICE_ID and --all option")
        raise click.Abort()

    if all_metric and metric:
        formatter.error("Cannot use both METRIC argument and --all option")
        raise click.Abort()

    if not all_metric and not device_id:
        formatter.error("Must provide either DEVICE_ID or --all option")
        raise click.Abort()

    if all_metric and metrics:
        formatter.error(
            "Cannot use --metrics with --all option",
            hint="Use --all <metric> for single metric comparison",
        )
        raise click.Abort()

    if not all_metric and not home_id:
        formatter.error("--home-id is required when not using --all")
        raise click.Abort()

    # Validation for non-all mode: exactly one of metric or --metrics
    if not all_metric:
        if metric and metrics:
            formatter.error(
                "Cannot specify both METRIC argument and --metrics option",
                hint=(
                    "Use either 'viz plot <device> <metric>' OR "
                    "'viz plot <device> --metrics <m1>,<m2>'"
                ),
            )
            raise click.Abort()

        if not metric and not metrics:
            formatter.error(
                "Either METRIC argument or --metrics option is required",
                hint=(
                    "Usage: 'viz plot <device> <metric>' OR "
                    "'viz plot <device> --metrics <m1>,<m2>'"
                ),
            )
            raise click.Abort()

    try:
        api = ctx.get_api_client()

        if all_metric:
            # --all mode: create comparison plot across all devices
            homes = api.get_homes()

            if not homes:
                formatter.warning(
                    "No homes found",
                    action="Check that your Tibber account has homes configured",
                )
                return

            # Collect all devices from all homes
            all_devices = []
            for home in homes:
                devices = api.get_devices(home.id)
                all_devices.extend(devices)

            if not all_devices:
                formatter.warning(
                    "No devices found",
                    action="Check that devices are connected to your Tibber account",
                )
                return

            # Fetch measurements for all devices
            devices_with_measurements = []
            for device in all_devices:
                measurements = ctx.database.get_measurements(
                    device_id=device.id, start_time=start, end_time=end
                )
                if measurements:
                    devices_with_measurements.append((device, measurements))

            if not devices_with_measurements:
                formatter.warning(
                    "No measurements found for any device",
                    action="Try monitoring devices first with 'tibber-explorer monitor'",
                )
                return

            # Create comparison plot
            visualizer = Visualizer()
            fig = visualizer.create_comparison_plot(devices_with_measurements, all_metric)

            # Save plot
            if not output:
                output = f"plot_all_{all_metric}.html"

            visualizer.save_plot(fig, Path(output))

            formatter.success(
                f"Comparison plot created for {len(devices_with_measurements)} device(s)"
            )
            formatter.file_info(Path(output).absolute())

        else:
            # Single device mode (original behavior)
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
                    action="Try monitoring the device first with 'tibber-explorer monitor'",
                )
                return

            # Get available metrics from measurements
            all_metrics = set()
            for m in measurements:
                all_metrics.update(m.values.keys())
            available_metrics = sorted(all_metrics)

            visualizer = Visualizer()

            # Branch: single metric or multiple metrics
            if metric:
                # Single metric mode
                try:
                    resolved_metric = resolve_metric(metric, available_metrics)
                except ValidationError as e:
                    formatter.error(str(e))
                    raise click.Abort()

                # Determine output path
                if not output:
                    output = f"plot_{device.id[:8]}_{resolved_metric}.html"

                output_path = Path(output).resolve()

                # Create single-metric plot
                fig = visualizer.create_time_series_plot(measurements, device, resolved_metric)
                visualizer.save_plot(fig, output_path)

                # Get file size for display
                file_size = output_path.stat().st_size if output_path.exists() else None

                # Display success with file info
                formatter.success(f"Created plot for {device.name} - {resolved_metric}")
                formatter.file_info(output_path, size=file_size)
                formatter.info("Open the file in a browser to view the interactive plot")

            else:
                # Multiple metrics mode
                assert metrics is not None  # Validation ensures this
                input_metrics = [m.strip() for m in metrics.split(",")]
                resolved_metrics = []
                for m in input_metrics:
                    try:
                        resolved_metric = resolve_metric(m, available_metrics)
                        resolved_metrics.append(resolved_metric)
                    except ValidationError as e:
                        formatter.error(str(e))
                        raise click.Abort()

                # Determine output path
                if not output:
                    output = f"plot_{device.id[:8]}_multi.html"

                output_path = Path(output).resolve()

                # Create multi-metric plot
                fig = visualizer.create_multi_metric_plot(
                    measurements, device, resolved_metrics
                )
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


@viz.command("live")
@click.argument("home_id", required=False)
@click.option("--all", "-a", is_flag=True, help="Monitor all devices across all homes")
@click.option(
    "--device-id",
    "-d",
    help="Monitor specific device by name, ID, or ID prefix",
)
@click.option(
    "--min-interval", type=int, default=60, help="Minimum poll interval in seconds (default: 60)"
)
@click.option(
    "--max-interval",
    type=int,
    default=3600,
    help="Maximum poll interval in seconds (default: 3600)",
)
@click.pass_obj
def viz_live(
    ctx: AppContext,
    home_id: str | None,
    all: bool,
    device_id: str | None,
    min_interval: int,
    max_interval: int,
):
    """Live visualization of device metrics in real-time.

    Shows real-time metric updates combining historical data from database
    with live monitoring data.

    HOME_ID: Home name, ID, or ID prefix (optional if --all is used)
    """
    import logging
    import signal

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.display import MetricsDisplay
    from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig

    # Validation: must provide either home_id or --all, but not both
    if all and home_id:
        formatter.error("Cannot use both HOME_ID and --all flag")
        raise click.Abort()

    if not all and not home_id:
        formatter.error("Must provide either HOME_ID or --all flag")
        raise click.Abort()

    if all and device_id:
        formatter.error("Cannot use --device-id with --all flag")
        raise click.Abort()

    # Configure minimal logging (errors only)
    logging.basicConfig(
        level=logging.ERROR,
        format="%(asctime)s - %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        api = ctx.get_api_client()

        # Collect homes and devices based on flags
        if all:
            # Monitor all devices across all homes
            homes = api.get_homes()

            if not homes:
                formatter.warning(
                    "No homes found",
                    action="Check that your Tibber account has homes configured",
                )
                return

            # Collect all devices from all homes
            all_devices = []
            for home in homes:
                devices = api.get_devices(home.id)
                all_devices.extend(devices)

            if not all_devices:
                formatter.warning(
                    "No devices found",
                    action="Check that devices are connected to your Tibber account",
                )
                return

            # For --all mode, we need to track home_id per device
            # Store as list of (home, devices) tuples
            homes_with_devices = []
            for home in homes:
                devices = api.get_devices(home.id)
                if devices:
                    homes_with_devices.append((home, devices))

            # Flatten for display
            all_display_devices = []
            for _, devs in homes_with_devices:
                all_display_devices.extend(devs)

        else:
            # Monitor devices in specific home
            try:
                home = resolve_home(home_id, api)
            except ValidationError as e:
                formatter.error(str(e))
                raise click.Abort()

            if device_id:
                # Monitor single device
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
                        action="Check that devices are connected to your Tibber account",
                    )
                    return

            homes_with_devices = [(home, devices)]
            all_display_devices = devices

        # Save homes and devices to database
        for home, devices in homes_with_devices:
            ctx.database.save_home(home)
            for device in devices:
                ctx.database.save_device(home.id, device)

        # Create monitor config
        config = MonitorConfig(
            min_poll_interval=min_interval,
            max_poll_interval=max_interval,
        )

        # Create metrics display with sparklines and trends
        display = MetricsDisplay(all_display_devices, console, history_size=20)

        # For single home, simple setup
        if len(homes_with_devices) == 1:
            home, devices = homes_with_devices[0]

            monitor = DeviceMonitor(
                api, ctx.database, config, display_callback=display.update_device_data
            )

            # Setup graceful shutdown
            def signal_handler(sig, frame):
                formatter.warning("Stopping live visualization...")
                monitor.stop()
                display.stop()

            signal.signal(signal.SIGINT, signal_handler)

            # Start display and monitoring
            formatter.success(f"Starting live visualization for {len(devices)} device(s)")
            formatter.info(f"Home: {home.name}")
            formatter.info(f"Min interval: {min_interval}s, Max interval: {max_interval}s")
            formatter.info("Press Ctrl+C to stop\n")

            with display.start():
                monitor.monitor_devices(home.id, devices)

            formatter.success("Live visualization stopped")

        else:
            formatter.error("Live visualization with --all flag is not yet supported")
            formatter.info("Use with a specific home: viz live <home>")
            raise click.Abort()

    except Exception as e:
        formatter.error(f"Error starting live visualization: {e}")
        raise click.Abort()


if __name__ == "__main__":
    cli()
