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
    generate_unique_filename,
    match_metrics,
    parse_metric_patterns,
    resolve_device,
    resolve_home,
    resolve_metric,
    sanitize_metric_name,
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


@cli.command("config")
@click.pass_obj
def config(ctx: AppContext):
    """Show current configuration and system information."""
    # Configuration table
    config_table = Table(title="Configuration")
    config_table.add_column("Setting", style="cyan")
    config_table.add_column("Value", style="green")

    # Show partial client ID for security
    client_id_display = (
        ctx.config.client_id[:10] + "..."
        if len(ctx.config.client_id) > 10
        else ctx.config.client_id
    )
    config_table.add_row("Client ID", client_id_display)
    config_table.add_row("Redirect URI", ctx.config.redirect_uri)
    config_table.add_row("API Base URL", ctx.config.api_base_url)

    console.print(config_table)
    console.print()  # Add spacing between tables

    # System information table
    info_table = Table(title="System Information")
    info_table.add_column("Item", style="cyan")
    info_table.add_column("Path", style="green")

    # Use absolute paths for clarity
    data_dir = Path(ctx.data_dir).resolve()
    cache_dir = Path(ctx.cache_dir).resolve()
    db_path = (data_dir / "tibber.db").resolve()
    token_path = (cache_dir / "token.json").resolve()

    info_table.add_row("Data Directory", str(data_dir))
    info_table.add_row("Cache Directory", str(cache_dir))
    info_table.add_row("Database", str(db_path))
    info_table.add_row("Token File", str(token_path))

    console.print(info_table)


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
            f"Authentication failed: {e}", hint="Check your client credentials and try again"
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
            "Token expired", action="It will be automatically refreshed on next API call"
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
            f"Refresh failed: {e}", hint="Try logging in again with 'tibber-explorer auth login'"
        )
        raise click.Abort()


# ============================================================================
# HOMES COMMANDS
# ============================================================================


@cli.command("homes")
@click.option("--full-id", "-f", is_flag=True, help="Display full home IDs")
@click.pass_obj
def homes(ctx: AppContext, full_id: bool):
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


@cli.command("devices")
@click.argument("home_id", required=False)
@click.option("--everywhere", "-e", is_flag=True, help="Show devices from all homes")
@click.option("--full-id", "-f", is_flag=True, help="Display full device IDs (one per line)")
@click.pass_obj
def devices(ctx: AppContext, home_id: str | None, everywhere: bool, full_id: bool):
    """List devices for a specific home or all homes.

    HOME_ID: The ID of the home (use 'homes' to get IDs)
    """
    # Validation: check for missing arguments before entering try block
    if not home_id and not everywhere:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
        raise click.Abort()

    try:
        api = ctx.get_api_client()

        if everywhere:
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
            # Single home mode - resolve home by name or ID (smart resolution)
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
# EXPORT COMMAND
# ============================================================================


@cli.command("export")
@click.argument("home_id", required=False)
@click.argument("device_id", required=False)
@click.option("--all", "-a", is_flag=True, help="Export all devices in the home")
@click.option("--everywhere", is_flag=True, help="Export all devices from all homes")
@click.option(
    "--format", "-f", type=click.Choice(["csv", "json"]), default="csv", help="Export format"
)
@click.option(
    "--output", "-o", type=click.Path(), help="Output file path (default: device_<id>.<format>)"
)
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", type=click.DateTime(), help="End time (ISO format)")
@click.option(
    "--metrics",
    "-m",
    type=str,
    help="Comma-separated list of metrics to export (supports glob patterns, ! for exclusion)",
)
@click.option("--split", is_flag=True, help="Create separate file per metric (CSV only)")
@click.pass_obj
def export_cmd(
    ctx: AppContext,
    home_id: str | None,
    device_id: str | None,
    all: bool,
    everywhere: bool,
    format: str,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
    metrics: str | None,
    split: bool,
):
    """Export device measurements to CSV or JSON.

    HOME_ID: Home name, ID, or ID prefix (optional if --everywhere is used)
    DEVICE_ID: Device name, ID, or ID prefix (optional if --all or --everywhere is used)
    """
    from pathlib import Path

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import MeasurementExporter

    # Validation: check flag combinations
    if everywhere and all:
        formatter.error(
            "Cannot use both --all and --everywhere flags",
            hint="Use either 'data export <home> --all' for one home OR "
            "'data export --everywhere' for all homes",
        )
        raise click.Abort()

    if everywhere and home_id:
        formatter.error(
            "Cannot use HOME_ID with --everywhere flag",
            hint="Use 'data export --everywhere' without HOME_ID to export from all homes",
        )
        raise click.Abort()

    if everywhere and device_id:
        formatter.error(
            "Cannot use DEVICE_ID with --everywhere flag",
            hint="Use 'data export --everywhere' to export all devices from all homes",
        )
        raise click.Abort()

    if all and device_id:
        formatter.error(
            "Cannot specify both DEVICE_ID and --all flag",
            hint="Use either 'data export <home> <device>' OR 'data export <home> --all'",
        )
        raise click.Abort()

    # Validate that --all flag requires HOME_ID
    if all and not home_id:
        formatter.error(
            "Cannot use --all flag without HOME_ID",
            hint="Use 'export <home> --all' OR 'export --everywhere'",
        )
        raise click.Abort()

    # Check for missing arguments - show help instead of error
    if not device_id and not all and not everywhere:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
        raise click.Abort()

    # Validate --split requires CSV format
    if split and format != "csv":
        formatter.error(
            "--split flag requires CSV format",
            hint="Use '--split --format csv' or remove --split for JSON export",
        )
        raise click.Abort()

    # Auto-create output directory if using --split
    if split and output:
        output_path = Path(output)
        if output_path.exists() and output_path.is_file():
            formatter.error(
                "--split requires --output to be a directory, not a file",
                hint="Use --output /path/to/directory/ with --split",
            )
            raise click.Abort()
        # Create directory if it doesn't exist
        output_path.mkdir(parents=True, exist_ok=True)

    try:
        api = ctx.get_api_client()

        if everywhere:
            # Export all devices from all homes
            homes = api.get_homes()

            if not homes:
                formatter.warning(
                    "No homes found",
                    action="Check that your Tibber account has homes configured",
                )
                return

            # Determine output directory
            if output:
                output_path = Path(output)
                # If output looks like a file (has extension), use parent directory
                if output_path.suffix:
                    output_dir = output_path.parent
                else:
                    output_dir = output_path
                    output_dir.mkdir(parents=True, exist_ok=True)
            else:
                output_dir = Path.cwd()

            # Track all exported files
            all_exported_files = []
            total_exported = 0
            total_devices = 0

            for home in homes:
                devices = api.get_devices(home.id)

                if not devices:
                    formatter.warning(f"No devices found in home: {home.name}")
                    continue

                formatter.info(f"Exporting from home: {home.name}")

                for device in devices:
                    measurements = ctx.database.get_measurements(
                        device_id=device.id,
                        start_time=start,
                        end_time=end,
                    )

                    if not measurements:
                        formatter.warning(f"  No measurements for device: {device.name}")
                        continue

                    # Discover available metrics from measurements
                    available_metrics = set()
                    for m in measurements:
                        available_metrics.update(m.values.keys())

                    # If --metrics provided, match patterns
                    selected_metrics = None
                    if metrics:
                        include_patterns, exclude_patterns = parse_metric_patterns(metrics)
                        selected_metrics = match_metrics(
                            available_metrics, include_patterns, exclude_patterns
                        )

                    exporter = MeasurementExporter()

                    if split:
                        # Split into separate files per metric
                        metrics_to_export = (
                            selected_metrics if selected_metrics else available_metrics
                        )

                        for metric in sorted(metrics_to_export):
                            # Filter measurements to only this metric
                            metric_measurements = []
                            for m in measurements:
                                if metric in m.values:
                                    from tibber_explorer.models import HistoricalDataPoint

                                    metric_measurements.append(
                                        HistoricalDataPoint(
                                            timestamp=m.timestamp,
                                            values={metric: m.values[metric]},
                                        )
                                    )

                            # Skip if no data for this metric
                            if not metric_measurements:
                                continue

                            # Generate unique filename with home name prefix
                            sanitized_metric = sanitize_metric_name(metric)
                            base_name = f"{home.name}_{device.id[:8]}_{sanitized_metric}"
                            filename = generate_unique_filename(base_name, output_dir, format)
                            file_path = (output_dir / filename).resolve()

                            # Export to file
                            if format == "csv":
                                exporter.export_to_csv_file(
                                    metric_measurements, device, file_path
                                )
                            else:  # json
                                exporter.export_to_json_file(
                                    metric_measurements, device, file_path
                                )

                            all_exported_files.append(file_path)
                            total_exported += len(metric_measurements)

                        total_devices += 1

                    else:
                        # Single file export with optional metric filtering
                        if selected_metrics:
                            # Filter measurements to selected metrics only
                            filtered_measurements = []
                            for m in measurements:
                                filtered_values = {
                                    k: v for k, v in m.values.items() if k in selected_metrics
                                }
                                if filtered_values:
                                    from tibber_explorer.models import HistoricalDataPoint

                                    filtered_measurements.append(
                                        HistoricalDataPoint(
                                            timestamp=m.timestamp, values=filtered_values
                                        )
                                    )
                            measurements = filtered_measurements

                            if not measurements:
                                formatter.warning(
                                    f"  No measurements matched selected metrics for "
                                    f"device: {device.name}"
                                )
                                continue

                        # Generate filename with home name prefix
                        base_name = f"{home.name}_{device.id[:8]}"
                        filename = generate_unique_filename(base_name, output_dir, format)
                        device_output = (output_dir / filename).resolve()

                        # Export data
                        if format == "csv":
                            exporter.export_to_csv_file(measurements, device, device_output)
                        else:  # json
                            exporter.export_to_json_file(measurements, device, device_output)

                        all_exported_files.append(device_output)
                        total_exported += len(measurements)
                        total_devices += 1

            # Show summary
            if all_exported_files:
                if split:
                    formatter.success(f"Exported {len(all_exported_files)} file(s):")
                    for file_path in all_exported_files:
                        size = file_path.stat().st_size
                        formatter.file_info(file_path, size=size)
                else:
                    formatter.success(
                        f"Total: Exported {total_exported} measurements from "
                        f"{total_devices} device(s) across {len(homes)} home(s)"
                    )
                    for file_path in all_exported_files:
                        formatter.file_info(file_path, size=file_path.stat().st_size)
            else:
                formatter.warning("No files exported (no data matched filters)")

            return

        # Resolve home by name or ID (required for non-everywhere mode)
        assert home_id is not None  # Validation ensures this
        try:
            home = resolve_home(home_id, api)
        except ValidationError as e:
            formatter.error(str(e))
            raise click.Abort()

        if all:
            # Export all devices in home
            devices = api.get_devices(home.id)

            if not devices:
                formatter.warning(
                    f"No devices found in home: {home.name}",
                    action="Check that devices are connected to your Tibber account",
                )
                return

            # Determine output directory
            if output:
                output_path = Path(output)
                # If output looks like a file (has extension), use parent directory
                if output_path.suffix:
                    output_dir = output_path.parent
                else:
                    output_dir = output_path
                    output_dir.mkdir(parents=True, exist_ok=True)
            else:
                output_dir = Path.cwd()

            # Track all exported files
            all_exported_files = []
            total_exported = 0

            # Export each device
            for device in devices:
                measurements = ctx.database.get_measurements(
                    device_id=device.id,
                    start_time=start,
                    end_time=end,
                )

                if not measurements:
                    formatter.warning(f"No measurements for device: {device.name}")
                    continue

                # Discover available metrics from measurements
                available_metrics = set()
                for m in measurements:
                    available_metrics.update(m.values.keys())

                # If --metrics provided, match patterns (only show feedback once per batch)
                selected_metrics = None
                if metrics:
                    include_patterns, exclude_patterns = parse_metric_patterns(metrics)
                    selected_metrics = match_metrics(
                        available_metrics, include_patterns, exclude_patterns
                    )

                exporter = MeasurementExporter()

                if split:
                    # Split into separate files per metric
                    metrics_to_export = selected_metrics if selected_metrics else available_metrics

                    for metric in sorted(metrics_to_export):
                        # Filter measurements to only this metric
                        metric_measurements = []
                        for m in measurements:
                            if metric in m.values:
                                from tibber_explorer.models import HistoricalDataPoint

                                metric_measurements.append(
                                    HistoricalDataPoint(
                                        timestamp=m.timestamp, values={metric: m.values[metric]}
                                    )
                                )

                        # Skip if no data for this metric
                        if not metric_measurements:
                            continue

                        # Generate unique filename with home name prefix
                        sanitized_metric = sanitize_metric_name(metric)
                        base_name = f"{home.name}_{device.id[:8]}_{sanitized_metric}"
                        filename = generate_unique_filename(base_name, output_dir, format)
                        file_path = (output_dir / filename).resolve()

                        # Export to file
                        if format == "csv":
                            exporter.export_to_csv_file(metric_measurements, device, file_path)
                        else:  # json
                            exporter.export_to_json_file(metric_measurements, device, file_path)

                        all_exported_files.append(file_path)
                        total_exported += len(metric_measurements)

                else:
                    # Single file export with optional metric filtering
                    if selected_metrics:
                        # Filter measurements to selected metrics only
                        filtered_measurements = []
                        for m in measurements:
                            filtered_values = {
                                k: v for k, v in m.values.items() if k in selected_metrics
                            }
                            if filtered_values:
                                from tibber_explorer.models import HistoricalDataPoint

                                filtered_measurements.append(
                                    HistoricalDataPoint(
                                        timestamp=m.timestamp, values=filtered_values
                                    )
                                )
                        measurements = filtered_measurements

                        if not measurements:
                            formatter.warning(
                                f"No measurements matched selected metrics for "
                                f"device: {device.name}"
                            )
                            continue

                    # Generate filename with home name prefix
                    base_name = f"{home.name}_{device.id[:8]}"
                    filename = generate_unique_filename(base_name, output_dir, format)
                    device_output = (output_dir / filename).resolve()

                    # Export data
                    if format == "csv":
                        exporter.export_to_csv_file(measurements, device, device_output)
                    else:  # json
                        exporter.export_to_json_file(measurements, device, device_output)

                    all_exported_files.append(device_output)
                    total_exported += len(measurements)

            # Show summary
            if all_exported_files:
                if split:
                    formatter.success(f"Exported {len(all_exported_files)} file(s):")
                    for file_path in all_exported_files:
                        size = file_path.stat().st_size
                        formatter.file_info(file_path, size=size)
                else:
                    formatter.success(
                        f"Exported {total_exported} measurements from {len(devices)} device(s)"
                    )
                    for file_path in all_exported_files:
                        formatter.file_info(
                            file_path,
                            size=file_path.stat().st_size,
                            records=total_exported // len(all_exported_files),
                        )
            else:
                formatter.warning("No files exported (no data matched filters)")

            return

        # Single device export
        # Resolve device by name or ID (within home context)
        assert device_id is not None  # Validation ensures this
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
                action="Try monitoring the device first with 'tibber-explorer monitor start'",
            )
            return

        # Discover available metrics from measurements
        available_metrics = set()
        for m in measurements:
            available_metrics.update(m.values.keys())

        # If --metrics provided, match patterns
        selected_metrics = None
        if metrics:
            include_patterns, exclude_patterns = parse_metric_patterns(metrics)
            selected_metrics = match_metrics(available_metrics, include_patterns, exclude_patterns)

        # Determine output directory and track exported files
        exported_files = []
        if output:
            if split:
                output_dir = Path(output)
            else:
                output_dir = Path(output).parent
                if output_dir == Path("."):
                    output_dir = Path.cwd()
        else:
            output_dir = Path.cwd()

        exporter = MeasurementExporter()

        if split:
            # Split into separate files per metric
            metrics_to_export = selected_metrics if selected_metrics else available_metrics

            for metric in sorted(metrics_to_export):
                # Filter measurements to only this metric
                metric_measurements = []
                for m in measurements:
                    if metric in m.values:
                        from tibber_explorer.models import HistoricalDataPoint

                        metric_measurements.append(
                            HistoricalDataPoint(
                                timestamp=m.timestamp, values={metric: m.values[metric]}
                            )
                        )

                # Skip if no data for this metric
                if not metric_measurements:
                    continue

                # Generate unique filename
                sanitized_metric = sanitize_metric_name(metric)
                base_name = f"device_{device.id[:8]}_{sanitized_metric}"
                filename = generate_unique_filename(base_name, output_dir, format)
                file_path = (output_dir / filename).resolve()

                # Export to file
                if format == "csv":
                    exporter.export_to_csv_file(metric_measurements, device, file_path)
                else:  # json
                    exporter.export_to_json_file(metric_measurements, device, file_path)

                exported_files.append(file_path)

            # Show summary
            if exported_files:
                formatter.success(f"Exported {len(exported_files)} file(s):")
                for file_path in exported_files:
                    size = file_path.stat().st_size
                    formatter.file_info(file_path, size=size)
            else:
                formatter.warning("No files exported (no data matched filters)")

        else:
            # Single file export with optional metric filtering
            if selected_metrics:
                # Filter measurements to selected metrics only
                filtered_measurements = []
                for m in measurements:
                    filtered_values = {
                        k: v for k, v in m.values.items() if k in selected_metrics
                    }
                    if filtered_values:
                        from tibber_explorer.models import HistoricalDataPoint

                        filtered_measurements.append(
                            HistoricalDataPoint(timestamp=m.timestamp, values=filtered_values)
                        )
                measurements = filtered_measurements

                if not measurements:
                    formatter.warning("No measurements matched the selected metrics")
                    return

            # Determine output path
            if not output:
                output = f"device_{device.id[:8]}.{format}"

            output_path = Path(output).resolve()

            # Export data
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
@click.option("--everywhere", "-e", is_flag=True, help="Monitor all devices across all homes")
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
    everywhere: bool,
    device_id: str | None,
    min_interval: int,
    max_interval: int,
    verbose: bool,
    watch: bool,
):
    """Monitor devices in real-time.

    HOME_ID: Home name, ID, or ID prefix (optional if --everywhere is used)
    """
    import logging
    import signal
    import threading

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig

    # Validation: check flag combinations
    if everywhere and home_id:
        formatter.error("Cannot use both HOME_ID and --everywhere flag")
        raise click.Abort()

    if everywhere and device_id:
        formatter.error("Cannot use --device-id with --everywhere flag")
        raise click.Abort()

    # Check for missing arguments - show help instead of error
    if not everywhere and not home_id:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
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
        if everywhere:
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

        # For --everywhere flag with --watch, we don't support live display yet
        if everywhere and watch:
            formatter.warning(
                "Live display (--watch) is not yet supported with --everywhere flag",
                action="Use --everywhere without --watch for now",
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
# STATS COMMAND
# ============================================================================


@cli.command("stats")
@click.argument("home_id", required=False)
@click.argument("device_id", required=False)
@click.option("--all", "-a", is_flag=True, help="Show stats for all devices in the home")
@click.option("--everywhere", is_flag=True, help="Show stats for all devices from all homes")
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def show(
    ctx: AppContext,
    home_id: str | None,
    device_id: str | None,
    all: bool,
    everywhere: bool,
    start: datetime | None,
    end: datetime | None,
):
    """Show statistics for device measurements.

    HOME_ID: Home name, ID, or ID prefix (optional if --everywhere is used)
    DEVICE_ID: Device name, ID, or ID prefix (optional if --all or --everywhere is used)
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import calculate_statistics

    # Validation: check flag combinations
    if everywhere and all:
        formatter.error(
            "Cannot use both --all and --everywhere flags",
            hint="Use either 'show <home> --all' for one home OR 'show --everywhere' for all homes",
        )
        raise click.Abort()

    if everywhere and home_id:
        formatter.error(
            "Cannot use HOME_ID with --everywhere flag",
            hint="Use 'show --everywhere' without HOME_ID to show stats from all homes",
        )
        raise click.Abort()

    if everywhere and device_id:
        formatter.error(
            "Cannot use DEVICE_ID with --everywhere flag",
            hint="Use 'show --everywhere' to show stats for all devices from all homes",
        )
        raise click.Abort()

    if all and device_id:
        formatter.error(
            "Cannot specify both DEVICE_ID and --all flag",
            hint="Use either 'show <home> <device>' OR 'show <home> --all'",
        )
        raise click.Abort()

    # Validate that --all flag requires HOME_ID
    if all and not home_id:
        formatter.error(
            "Cannot use --all flag without HOME_ID",
            hint="Use 'stats <home> --all' OR 'stats --everywhere'",
        )
        raise click.Abort()

    # Check for missing arguments - show help instead of error
    if not device_id and not all and not everywhere:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
        raise click.Abort()

    try:
        api = ctx.get_api_client()

        if everywhere:
            # Show stats for all devices from all homes
            homes = api.get_homes()

            if not homes:
                formatter.warning(
                    "No homes found",
                    action="Check that your Tibber account has homes configured",
                )
                return

            # Process each home
            for home_idx, home in enumerate(homes):
                if home_idx > 0:
                    console.print("\n")  # Add spacing between homes

                devices = api.get_devices(home.id)

                if not devices:
                    formatter.warning(f"No devices found in home: {home.name}")
                    continue

                formatter.info(f"Home: {home.name}")

                # Create separate table for each device
                for device in devices:
                    measurements = ctx.database.get_measurements(
                        device_id=device.id,
                        start_time=start,
                        end_time=end,
                    )

                    if not measurements:
                        formatter.warning(f"  No measurements for device: {device.name}")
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

            return

        # Resolve home by name or ID (required for non-everywhere mode)
        assert home_id is not None  # Validation ensures this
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
@click.argument("home_id", required=False)
@click.argument("device_id", required=False)
@click.argument("metric", required=False)
@click.option(
    "--cross-devices",
    "-a",
    "cross_devices_metric",
    help="Plot this metric across all devices in all homes (e.g., --cross-devices battery.level)",
)
@click.option("--metrics", "-m", help="Comma-separated list of metrics (alternative to METRIC)")
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output HTML file (default: plot_<device>_<metric>.html)",
)
@click.option("--start", "-s", type=click.DateTime(), help="Start time (ISO format)")
@click.option("--end", type=click.DateTime(), help="End time (ISO format)")
@click.pass_obj
def viz_plot(
    ctx: AppContext,
    home_id: str | None,
    device_id: str | None,
    metric: str | None,
    cross_devices_metric: str | None,
    metrics: str | None,
    output: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """Create time-series plot for device metrics.

    HOME_ID: Home name, ID, or ID prefix (optional if --cross-devices is used)
    DEVICE_ID: Device name, ID, or ID prefix (optional if --cross-devices is used)
    METRIC: Single metric name or prefix (use --metrics for multiple)

    Examples:
      Single device: viz plot <home> <device> <metric>
      Multiple metrics: viz plot <home> <device> --metrics m1,m2
      Cross-device comparison: viz plot --cross-devices <metric>
    """
    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.visualization import Visualizer

    # Validation: check flag combinations
    if cross_devices_metric and device_id:
        formatter.error("Cannot use both DEVICE_ID and --cross-devices option")
        raise click.Abort()

    if cross_devices_metric and metric:
        formatter.error("Cannot use both METRIC argument and --cross-devices option")
        raise click.Abort()

    if cross_devices_metric and metrics:
        formatter.error(
            "Cannot use --metrics with --cross-devices option",
            hint="Use --cross-devices <metric> for single metric comparison",
        )
        raise click.Abort()

    # Validation for conflicting metric options in non-cross-devices mode
    if not cross_devices_metric and metric and metrics:
        formatter.error(
            "Cannot specify both METRIC argument and --metrics option",
            hint=(
                "Use either 'viz plot <home> <device> <metric>' OR "
                "'viz plot <home> <device> --metrics <m1>,<m2>'"
            ),
        )
        raise click.Abort()

    # Check for missing arguments - show help instead of error
    if not cross_devices_metric and not device_id:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
        raise click.Abort()

    if not cross_devices_metric and not metric and not metrics:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
        raise click.Abort()

    try:
        api = ctx.get_api_client()

        if cross_devices_metric:
            # --cross-devices mode: create comparison plot across all devices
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
            fig = visualizer.create_comparison_plot(devices_with_measurements, cross_devices_metric)

            # Save plot
            if not output:
                output = f"plot_all_{cross_devices_metric}.html"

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


@viz.command("live")
@click.argument("home_id", required=False)
@click.option("--everywhere", "-e", is_flag=True, help="Monitor all devices across all homes")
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
    everywhere: bool,
    device_id: str | None,
    min_interval: int,
    max_interval: int,
):
    """Live visualization of device metrics in real-time.

    Shows real-time metric updates combining historical data from database
    with live monitoring data.

    HOME_ID: Home name, ID, or ID prefix (optional if --everywhere is used)
    """
    import logging
    import signal

    from tibber_explorer.cli_formatting import formatter
    from tibber_explorer.display import MetricsDisplay
    from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig

    # Validation: check flag combinations
    if everywhere and home_id:
        formatter.error("Cannot use both HOME_ID and --everywhere flag")
        raise click.Abort()

    if everywhere and device_id:
        formatter.error("Cannot use --device-id with --everywhere flag")
        raise click.Abort()

    # Check for missing arguments - show help instead of error
    if not everywhere and not home_id:
        click_ctx = click.get_current_context()
        click.echo(click_ctx.get_help())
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
        if everywhere:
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

            # For --everywhere mode, we need to track home_id per device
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
            formatter.error("Live visualization with --everywhere flag is not yet supported")
            formatter.info("Use with a specific home: viz live <home>")
            raise click.Abort()

    except Exception as e:
        formatter.error(f"Error starting live visualization: {e}")
        raise click.Abort()


if __name__ == "__main__":
    cli()
