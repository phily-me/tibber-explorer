"""CLI utility functions and helpers."""

import webbrowser
from functools import wraps
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import click
from rich.console import Console

from tibber_explorer.auth import OAuthClient

console = Console()


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """Handle OAuth callback requests."""

    # Class variables to capture callback data
    authorization_code: str | None = None
    state: str | None = None
    error: str | None = None

    def do_GET(self) -> None:
        """Handle GET request to callback endpoint."""
        parsed = urlparse(self.path)

        if parsed.path == "/callback":
            params = parse_qs(parsed.query)

            if "error" in params:
                OAuthCallbackHandler.error = params["error"][0]
                self._send_error_response("Authorization failed")
            elif "code" in params and "state" in params:
                OAuthCallbackHandler.authorization_code = params["code"][0]
                OAuthCallbackHandler.state = params["state"][0]
                self._send_success_response()
            else:
                self._send_error_response("Invalid callback parameters")
        else:
            self._send_error_response("Invalid path")

    def _send_success_response(self) -> None:
        """Send success HTML response."""
        html = """
        <html>
        <head>
            <title>Authorization Successful</title>
            <style>
                body {
                    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                }
                .container {
                    background: white;
                    padding: 3rem;
                    border-radius: 10px;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    text-align: center;
                }
                h1 { color: #667eea; margin-bottom: 1rem; }
                p { color: #666; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Authorization Successful!</h1>
                <p>You can close this window and return to the terminal.</p>
            </div>
        </body>
        </html>
        """
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(html.encode())

    def _send_error_response(self, message: str) -> None:
        """Send error HTML response."""
        html = f"""
        <html>
        <head>
            <title>Authorization Failed</title>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
                }}
                .container {{
                    background: white;
                    padding: 3rem;
                    border-radius: 10px;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    text-align: center;
                }}
                h1 {{ color: #f5576c; margin-bottom: 1rem; }}
                p {{ color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>✗ Authorization Failed</h1>
                <p>{message}</p>
            </div>
        </body>
        </html>
        """
        self.send_response(400)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(html.encode())

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        """Suppress default logging."""
        pass


def start_oauth_flow(oauth_client: OAuthClient) -> tuple[str, str]:
    """Start OAuth flow with local callback server.

    Args:
        oauth_client: OAuth client instance

    Returns:
        Tuple of (authorization_code, state)

    Raises:
        RuntimeError: If OAuth flow fails
    """
    # Reset class variables
    OAuthCallbackHandler.authorization_code = None
    OAuthCallbackHandler.state = None
    OAuthCallbackHandler.error = None

    # Get authorization URL
    auth_url, expected_state = oauth_client.get_authorization_url()

    # Extract port from redirect URI
    redirect_uri = oauth_client.config.redirect_uri
    parsed_redirect = urlparse(redirect_uri)
    port = parsed_redirect.port or 8080

    # Start local server on configured port
    server = HTTPServer(("localhost", port), OAuthCallbackHandler)

    console.print("[cyan]Opening browser for authorization...[/cyan]")
    console.print(f"[dim]If browser doesn't open, visit: {auth_url}[/dim]\n")

    # Open browser
    webbrowser.open(auth_url)

    # Wait for callback
    console.print("[cyan]Waiting for authorization...[/cyan]")

    # Handle one request (the callback)
    server.handle_request()

    # Check results
    if OAuthCallbackHandler.error:
        raise RuntimeError(f"OAuth error: {OAuthCallbackHandler.error}")

    if not OAuthCallbackHandler.authorization_code:
        raise RuntimeError("No authorization code received")

    if not OAuthCallbackHandler.state:
        raise RuntimeError("No state received")

    return OAuthCallbackHandler.authorization_code, OAuthCallbackHandler.state


def require_auth(f):
    """Decorator to ensure user is authenticated."""

    @wraps(f)
    def wrapper(*args, **kwargs):
        ctx = click.get_current_context()
        app_ctx = ctx.obj

        token_data = app_ctx.token_manager.load_token()
        if not token_data:
            console.print(
                "[red]Error:[/red] Not authenticated. Run 'tibber-explorer auth login' first."
            )
            raise click.Abort()

        return f(*args, **kwargs)

    return wrapper


# ============================================================================
# Error Handling and Validation
# ============================================================================


class ValidationError(Exception):
    """Exception raised when validation fails."""

    pass


class MutuallyExclusiveOption(click.Option):
    """Click option that enforces mutual exclusion with other options.

    Usage:
        @click.option("--foo", cls=MutuallyExclusiveOption, mutually_exclusive=["bar"])
        @click.option("--bar", cls=MutuallyExclusiveOption, mutually_exclusive=["foo"])
    """

    def __init__(self, *args, **kwargs):
        """Initialize the mutually exclusive option.

        Args:
            mutually_exclusive: List of option names that are mutually exclusive with this one
        """
        self.mutually_exclusive = set(kwargs.pop("mutually_exclusive", []))
        super().__init__(*args, **kwargs)

    def handle_parse_result(self, ctx, opts, args):
        """Check for mutual exclusion violations during parsing."""
        # Check if this option was provided
        current_opt = self.name in opts or any(alias in opts for alias in (self.opts or []))

        # Check for conflicts with mutually exclusive options
        if current_opt:
            for mutex_opt in self.mutually_exclusive:
                if mutex_opt in opts:
                    # Find the full option name for better error messages
                    this_opt_name = self.opts[0] if self.opts else self.name
                    raise click.UsageError(
                        f"Option {this_opt_name} is mutually exclusive with --{mutex_opt}"
                    )

        return super().handle_parse_result(ctx, opts, args)


def handle_cli_errors(error_msg_prefix: str = "", hints: dict | None = None):
    """Decorator to handle CLI errors consistently.

    Args:
        error_msg_prefix: Prefix for error messages
        hints: Dict mapping exception types to hint messages

    Returns:
        Decorated function with error handling
    """
    if hints is None:
        hints = {}

    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            try:
                return f(*args, **kwargs)
            except Exception as e:
                # Import formatter here to avoid circular imports
                from tibber_explorer.cli_formatting import formatter

                # Build error message
                if error_msg_prefix:
                    error_msg = f"{error_msg_prefix}: {e}"
                else:
                    error_msg = str(e)

                # Check for exception-specific hints
                hint = None
                for exc_type, exc_hint in hints.items():
                    if isinstance(e, exc_type):
                        hint = exc_hint
                        break

                # Display error with formatter
                formatter.error(error_msg, hint=hint)

                # Abort CLI
                raise click.Abort()

        return wrapper

    return decorator


def validate_authentication(token_manager) -> None:
    """Validate that user is authenticated.

    Args:
        token_manager: TokenManager instance

    Raises:
        ValidationError: If not authenticated or token is invalid
    """
    token_data = token_manager.load_token()

    if not token_data:
        raise ValidationError(
            "Not authenticated. Run 'tibber-explorer auth login' to authenticate."
        )

    if token_manager.is_token_expired(token_data):
        raise ValidationError(
            "Token expired or invalid. Run 'tibber-explorer auth login' to re-authenticate."
        )


def validate_home_exists(api_client, home_id: str):
    """Validate that a home exists and return it.

    Args:
        api_client: TibberAPIClient instance
        home_id: Home ID to validate

    Returns:
        Home object

    Raises:
        ValidationError: If home not found
    """
    homes = api_client.get_homes()

    if not homes:
        raise ValidationError("No homes found. Make sure you have access to at least one home.")

    for home in homes:
        if home.id == home_id:
            return home

    # Home not found - provide helpful error
    raise ValidationError(
        f"Home not found: {home_id}. Run 'tibber-explorer homes' to see available homes."
    )


def validate_device_exists(api_client, home_id: str, device_id: str):
    """Validate that a device exists and return it.

    Args:
        api_client: TibberAPIClient instance
        home_id: Home ID containing the device
        device_id: Device ID to validate

    Returns:
        Device object

    Raises:
        ValidationError: If device not found or API error occurs
    """
    try:
        device = api_client.get_device(home_id, device_id)

        if not device:
            raise ValidationError(
                f"Device not found: {device_id}. "
                f"Run 'tibber-explorer devices {home_id}' to see available devices."
            )

        return device

    except Exception as e:
        # Catch API errors and convert to ValidationError
        if isinstance(e, ValidationError):
            raise
        raise ValidationError(f"Failed to fetch device: {e}")


# ============================================================================
# Smart ID Resolution (Fuzzy Matching)
# ============================================================================


def resolve_home(input_str: str, api_client):
    """Resolve home by name or ID prefix.

    Resolution order:
    1. Exact name match (case-insensitive)
    2. ID prefix match
    3. Raise error with suggestions if ambiguous/not found

    Args:
        input_str: Home name, ID, or ID prefix
        api_client: TibberAPIClient instance

    Returns:
        Home object

    Raises:
        ValidationError: If not found or ambiguous
    """
    homes = api_client.get_homes()

    if not homes:
        raise ValidationError("No homes found. Make sure you have access to at least one home.")

    input_lower = input_str.lower()

    # Try exact name match (case-insensitive)
    for home in homes:
        if home.name.lower() == input_lower:
            return home

    # Try ID prefix match
    matching_homes = [h for h in homes if h.id.lower().startswith(input_lower)]

    if len(matching_homes) == 1:
        return matching_homes[0]
    elif len(matching_homes) > 1:
        # Ambiguous - multiple matches
        home_list = ", ".join([f"{h.name} ({h.id})" for h in matching_homes])
        raise ValidationError(
            f"Ambiguous home identifier '{input_str}'. Multiple matches found: {home_list}. "
            f"Please be more specific."
        )

    # Not found - provide helpful error
    available = ", ".join([f"{h.name} ({h.id[:16]}...)" for h in homes])
    raise ValidationError(
        f"Home not found: '{input_str}'. "
        f"Available homes: {available}. "
        f"Run 'tibber-explorer homes' to see all homes."
    )


def resolve_device(input_str: str, api_client, home_id: str | None = None):
    """Resolve device by name or ID prefix.

    Resolution order:
    1. Exact name match (case-insensitive)
    2. If multiple matches and home_id provided, filter by home
    3. If multiple matches without home_id, raise error
    4. ID prefix match
    5. Raise error with suggestions if not found

    Args:
        input_str: Device name, ID, or ID prefix
        api_client: TibberAPIClient instance
        home_id: Optional home ID for disambiguation

    Returns:
        Device object

    Raises:
        ValidationError: If not found or ambiguous
    """
    homes = api_client.get_homes()

    if not homes:
        raise ValidationError("No homes found. Make sure you have access to at least one home.")

    input_lower = input_str.lower()

    # If home_id provided, only search that home
    if home_id:
        devices = api_client.get_devices(home_id)

        # Try exact name match
        for device in devices:
            if device.info.name.lower() == input_lower:
                return device

        # Try ID prefix match
        matching_devices = [d for d in devices if d.id.lower().startswith(input_lower)]

        if len(matching_devices) == 1:
            return matching_devices[0]
        elif len(matching_devices) > 1:
            device_list = ", ".join([f"{d.info.name} ({d.id[:16]}...)" for d in matching_devices])
            raise ValidationError(
                f"Ambiguous device identifier '{input_str}' in home {home_id}. "
                f"Multiple matches: {device_list}. Please be more specific."
            )

        # Not found in this home
        available = ", ".join([f"{d.info.name} ({d.id[:16]}...)" for d in devices])
        raise ValidationError(
            f"Device not found: '{input_str}' in home {home_id}. Available devices: {available}"
        )

    # No home_id - search all homes
    all_matching_devices = []

    for home in homes:
        devices = api_client.get_devices(home.id)

        for device in devices:
            # Exact name match
            if device.info.name.lower() == input_lower:
                all_matching_devices.append((home, device))
            # ID prefix match
            elif device.id.lower().startswith(input_lower):
                all_matching_devices.append((home, device))

    if len(all_matching_devices) == 1:
        return all_matching_devices[0][1]
    elif len(all_matching_devices) > 1:
        # Multiple matches - user needs to specify home
        device_list = ", ".join([f"{d.info.name} in {h.name}" for h, d in all_matching_devices])
        raise ValidationError(
            f"Ambiguous device identifier '{input_str}'. Found in multiple homes: {device_list}. "
            f"Please specify --home <home_id> to disambiguate."
        )

    # Not found anywhere
    all_devices = []
    for home in homes:
        devices = api_client.get_devices(home.id)
        all_devices.extend([(home, d) for d in devices])

    if all_devices:
        available = ", ".join([f"{d.info.name} in {h.name}" for h, d in all_devices[:5]])
        if len(all_devices) > 5:
            available += f" (and {len(all_devices) - 5} more)"

        raise ValidationError(
            f"Device not found: '{input_str}'. "
            f"Available devices: {available}. "
            f"Run 'tibber-explorer devices --everywhere' to see all devices."
        )
    else:
        raise ValidationError("No devices found in any home.")


def resolve_metric(input_str: str, available_metrics: list[str]) -> str:
    """Resolve metric by name or prefix.

    Resolution order:
    1. Exact match (case-insensitive)
    2. Prefix match
    3. Raise error with suggestions if ambiguous/not found

    Args:
        input_str: Metric name or prefix
        available_metrics: List of available metric names

    Returns:
        Matched metric name

    Raises:
        ValidationError: If not found or ambiguous
    """
    if not available_metrics:
        raise ValidationError("No metrics available.")

    input_lower = input_str.lower()

    # Try exact match (case-insensitive)
    for metric in available_metrics:
        if metric.lower() == input_lower:
            return metric

    # Try prefix match
    matching_metrics = [m for m in available_metrics if m.lower().startswith(input_lower)]

    if len(matching_metrics) == 1:
        return matching_metrics[0]
    elif len(matching_metrics) > 1:
        # Ambiguous - multiple matches
        metric_list = ", ".join(matching_metrics)
        raise ValidationError(
            f"Ambiguous metric '{input_str}'. Multiple matches: {metric_list}. "
            f"Please be more specific."
        )

    # Not found - provide suggestions
    available = ", ".join(available_metrics)
    raise ValidationError(f"Metric not found: '{input_str}'. Available metrics: {available}")


def parse_metric_patterns(metrics_str: str) -> tuple[list[str], list[str]]:
    """Parse metric patterns into includes and excludes.

    Args:
        metrics_str: Comma-separated list of patterns (e.g., 'battery.*,!battery.capacity')

    Returns:
        Tuple of (include_patterns, exclude_patterns)
    """
    if not metrics_str:
        return [], []

    patterns = [p.strip() for p in metrics_str.split(",")]
    includes = [p for p in patterns if not p.startswith("!")]
    excludes = [p[1:] for p in patterns if p.startswith("!")]

    return includes, excludes


def match_metrics(
    available_metrics: set[str],
    include_patterns: list[str],
    exclude_patterns: list[str],
) -> set[str]:
    """Match patterns against available metrics.

    Args:
        available_metrics: Set of available metric names
        include_patterns: List of glob patterns to include
        exclude_patterns: List of glob patterns to exclude

    Returns:
        Set of matched metric names

    Raises:
        ValidationError: If no metrics match or all are excluded
    """
    import fnmatch

    import click

    if not include_patterns:
        # No include patterns means include all metrics
        included = available_metrics.copy()
    else:
        included = set()
        for pattern in include_patterns:
            matches = [m for m in available_metrics if fnmatch.fnmatch(m, pattern)]
            if not matches:
                available_list = ", ".join(sorted(available_metrics))
                raise ValidationError(
                    f"Pattern '{pattern}' matched no metrics.\nAvailable: {available_list}"
                )
            included.update(matches)
            # Show feedback
            click.echo(
                f"Pattern '{pattern}' matched {len(matches)} metric(s): "
                f"{', '.join(sorted(matches))}"
            )

    # Apply exclusions
    excluded = set()
    for pattern in exclude_patterns:
        matches = [m for m in included if fnmatch.fnmatch(m, pattern)]
        excluded.update(matches)
        if matches:
            click.echo(f"Excluding {len(matches)} metric(s): {', '.join(sorted(matches))}")

    result = included - excluded

    if not result:
        raise ValidationError("All metrics excluded by patterns")

    return result


def sanitize_metric_name(metric: str) -> str:
    """Sanitize metric name for use in filename.

    Args:
        metric: Original metric name (e.g., 'battery.level')

    Returns:
        Sanitized metric name (e.g., 'battery_level')
    """
    import re

    # Replace dots, slashes, backslashes with underscores
    sanitized = metric.replace(".", "_").replace("/", "_").replace("\\", "_")
    # Remove other problematic characters
    sanitized = re.sub(r"[^\w\-]", "_", sanitized)
    return sanitized


def generate_unique_filename(base_name: str, output_dir, format: str) -> str:
    """Generate unique filename, appending suffix if collision exists.

    Args:
        base_name: Base filename without extension (e.g., 'device_aHl1bmRh_battery_level')
        output_dir: Output directory Path object
        format: File format extension (e.g., 'csv', 'json')

    Returns:
        Unique filename with extension
    """
    from pathlib import Path

    if not isinstance(output_dir, Path):
        output_dir = Path(output_dir)

    counter = 0
    while True:
        if counter == 0:
            filename = f"{base_name}.{format}"
        else:
            filename = f"{base_name}_{counter}.{format}"

        if not (output_dir / filename).exists():
            return filename
        counter += 1
