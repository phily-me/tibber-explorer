# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Tibber Explorer is a Python 3.11+ CLI tool for exploring and monitoring the Tibber Data API. It's a fully functional production application with OAuth2 authentication, real-time monitoring, data persistence, and visualization capabilities.

## Development Commands

```bash
# Setup
just setup          # Create venv and install all dependencies

# Testing
just test           # Run all tests (164 tests)
just test-cov       # Run tests with coverage report
pytest tests/test_specific.py -v  # Run specific test file
pytest tests/test_file.py::test_function -v  # Run single test

# Code Quality
just lint           # Format and lint with ruff

# Development
just dev <args>     # Run CLI in development mode
.venv/bin/tibber-explorer <args>  # Run installed CLI
```

## Architecture Overview

### Layered Architecture

The codebase follows a clean architecture with clear separation of concerns:

**Layer 1: Configuration & Auth**
- `config.py`: Pydantic-based configuration with fail-fast validation (`extra="forbid"`)
- `auth.py`: OAuth2 with PKCE (RFC 7636) - TokenManager handles persistence

**Layer 2: API & Models**
- `client.py`: REST API client with automatic token refresh on 401
- `models.py`: Pydantic models for API responses (Home, Device, HistoricalDataPoint)
- Note: API is REST, not GraphQL (despite earlier docs mentioning GraphQL)

**Layer 3: Persistence**
- `persistence.py`: SQLite database with 5 tables
  - Foreign key constraints with CASCADE deletes
  - Index on `(device_id, timestamp)` for time-series queries
  - Upsert behavior using `INSERT ... ON CONFLICT DO UPDATE`

**Layer 4: Business Logic**
- `monitoring.py`: Adaptive polling with backoff (min 60s → max 3600s)
  - Increases interval when no changes detected
  - Resets to minimum on change
  - Independent tracking per device
- `visualization.py`: Plotly charts + CSV/JSON export
- `display.py`: Real-time terminal display with Rich

**Layer 5: CLI**
- `cli.py`: Click-based command structure
- `cli_utils.py`: Smart ID resolution (fuzzy matching by name/prefix)
- `cli_formatting.py`: Consistent output formatting with OutputFormatter

### Key Design Patterns

**Smart Resolution System** (`cli_utils.py`):
- Resolves home/device/metric by name, ID, or prefix
- Case-insensitive matching
- Provides helpful suggestions on ambiguity
- Used throughout CLI for better UX

**Flag Pattern for Batch Operations**:
- Commands with HOME_ID: use `--everywhere` flag to process all homes
- Commands with DEVICE_ID: use `--all` flag to process all devices in home
- Both flags can combine where it makes sense (e.g., `data export`)

Examples (updated 2025-12-04):
```bash
# Single device (HOME_ID first, then DEVICE_ID)
tibber-explorer stats <home> <device>
tibber-explorer export <home> <device>

# All devices in one home
tibber-explorer stats <home> --all
tibber-explorer export <home> --all

# All devices from all homes
tibber-explorer stats --everywhere
tibber-explorer export --everywhere

# Visualization commands
tibber-explorer viz plot <home> <device> <metric>
tibber-explorer viz plot --cross-devices <metric>  # Cross-device comparison
```

**Export Filtering and Splitting** (added 2025-12-04):
- `--metrics` flag: Filter which metrics to export (supports glob patterns)
- `--split` flag: Create separate files per metric (CSV only)
- Both flags work with single device, `--all`, and `--everywhere` modes

Examples:
```bash
# Export specific metrics only
tibber-explorer export <home> <device> --metrics "battery.*"
tibber-explorer export <home> <device> --metrics "battery.level,charging.power"

# Export all metrics except specific ones (negation)
tibber-explorer export <home> <device> --metrics "*,!charging.*"

# Split into separate files per metric
tibber-explorer export <home> <device> --split -o ./output_dir/

# Combine filtering and splitting
tibber-explorer export <home> --all --metrics "battery.*" --split -o ./output_dir/
tibber-explorer export --everywhere --metrics "*,!temperature" --split -o ./all_data/
```

**Pattern Syntax**:
- Exact match: `battery.level`
- Glob patterns: `battery.*`, `*.level`, `*`
- Multiple patterns: `battery.*,charging.*` (comma-separated)
- Negation: `*,!charging.*` (all except charging metrics)
- Complex: `battery.*,charging.*,!battery.capacity`

**File Naming**:
- Single device: `device_{id[:8]}_{metric}.csv`
- Batch operations: `{home}_{device[:8]}_{metric}.csv`
- Metric names sanitized: dots and slashes become underscores
- Collisions handled: `_1`, `_2`, etc. suffixes added

**Validation**:
- `--split` requires CSV format (error if used with JSON)
- `--split` with `--output` requires directory path (not file)
- Pattern matches nothing: error with available metrics shown
- All metrics excluded: error

**Parameter Position Pattern**:
- HOME_ID and DEVICE_ID follow consistent positioning rules:
  - **Positional**: Used when the entity is the **primary target** of the command
    - Example: `stats <device>` - device is the main focus
    - Example: `export <device>` - device is what we're exporting
  - **Option (`-d/--device-id`)**: Used when the entity is an **optional filter**
    - Example: `monitor -d <device>` - optionally filter monitoring to one device
    - Example: `viz live -d <device>` - optionally filter live view to one device
- This distinction helps users understand command semantics:
  - Positional = "operate on this specific thing"
  - Option = "optionally narrow down what you're viewing"

**Short Flag Conventions**:
- `-e` is reserved exclusively for `--everywhere` (scope expansion)
- Time filters (`--start`, `--end`) use long form only (no short flags)
- `-d` for `--device-id` (when used as option), `-a` for `--all`
- `-a` also used for `--cross-devices` in `viz plot` command

**Validation Philosophy** (updated 2025-12-04):
- Custom error messages ONLY for conflicting options (--all AND DEVICE_ID, etc.)
- Missing arguments show Click's native usage message via `UsageError`
- Reduced manual validation from ~150 lines to ~50 lines
- Better UX: users see full command help instead of custom hints

**Fail-Fast Philosophy**:
- All Pydantic models use `extra="forbid"` to catch unknown fields
- No default fallback values in config
- Validation errors abort with helpful hints

### Database Schema

SQLite with 5 tables:
- `homes`: Basic home info
- `devices`: Device info with nested `DeviceInfo` model
- `device_attributes`: Removed (legacy, no longer used)
- `device_capabilities`: Removed (legacy, no longer used)
- `measurements`: Time-series data with JSON-serialized values

**Important**: Device model changed during development. It now has:
- `info: DeviceInfo` (nested structure with name/brand/model)
- `supported_history: SupportedHistory` (resolutions available)
- Property accessors for backward compatibility (device.name, device.brand, etc.)

### Testing Strategy

**164 tests total** - fully passing

Test structure mirrors source:
- `test_config.py`: 7 tests
- `test_auth.py`: 9 tests
- `test_models.py`: 12 tests
- `test_client.py`: 9 tests
- `test_persistence.py`: 17 tests
- `test_monitoring.py`: 11 tests
- `test_visualization.py`: 19 tests
- `test_cli*.py`: 70 tests (CLI, formatting, utilities, resolution, stats)

**TDD approach**: Write tests first, implement to pass, refactor.

**Test fixtures**: Use `create_test_device()` helper in `tests/conftest.py` for consistent device fixtures.

### OAuth Configuration

Two separate base URLs:
- `oauth_base_url`: `https://thewall.tibber.com` (for OAuth endpoints)
- `api_base_url`: `https://data-api.tibber.com` (for API calls)

OAuth endpoints:
- `/connect/authorize` (not `/oauth/authorize`)
- `/connect/token` (not `/oauth/token`)

Required scopes:
```
openid profile email offline_access data-api-user-read data-api-homes-read data-api-devices-read
```

### CLI Command Structure

Commands are organized as follows:

**Top-level commands** (single action):
- `config`: Show configuration and system information
- `homes`: List all Tibber homes
- `devices`: List devices for a home
- `export`: Export historical data
- `monitor`: Monitor devices in real-time
- `stats`: Show device statistics

**Command groups** (multiple subcommands):
- `auth`: OAuth authentication (login, status, logout, refresh)
- `viz`: Visualization commands (plot, live)

**Recent changes** (2025-12-04):
- Renamed `show` to `stats` (top-level command)
- Merged `config show` and `config info` into single `config` command
- Moved `data export` to top-level `export` command
- Flattened single-subcommand groups: `config show` → `config`, `homes list` → `homes`, `devices list` → `devices`
- HOME_ID/DEVICE_ID standardized to positional arguments
- Validation simplified to show usage for missing args
- All commands support `--all` and/or `--everywhere` flags consistently

### Common Patterns

**Adding a new CLI command**:
1. Add command function with proper decorators
2. Use `cli_utils` for resolution (resolve_home, resolve_device, resolve_metric)
3. Use `cli_formatting.formatter` for consistent output
4. Add validation with helpful error messages
5. Write tests in `tests/test_cli.py`

**Working with measurements**:
```python
# Fetch from database
measurements = database.get_measurements(
    device_id=device.id,
    start_time=start,  # Optional datetime
    end_time=end,      # Optional datetime
)

# Values are stored as JSON in measurements.values dict
for m in measurements:
    m.timestamp  # datetime
    m.values     # dict[str, float]
```

**Monitoring flow**:
```python
monitor = DeviceMonitor(api, database, config)
# Optional: pass display_callback for real-time display
monitor.monitor_devices(home_id, devices)
# Handles pagination, change detection, adaptive polling
```

### Platform Specifics

Uses `platformdirs` for OS-specific paths:
- **Data dir**: Database storage (tibber.db)
- **Cache dir**: Token storage (token.json)

Paths vary by OS:
- macOS: `~/Library/Application Support/tibber-explorer`
- Linux: `~/.local/share/tibber-explorer`
- Windows: `%LOCALAPPDATA%\tibber-explorer`

### Code Style

- Python 3.11+ with strict type hints
- Ruff for linting/formatting (line length: 100)
- mypy with strict mode enabled
- No emojis in code or output (unless explicitly requested by user)

### Important Implementation Details

**Monitoring capability handling** (`monitoring.py:182-183`):
- Device.capabilities can be a list of dicts (not objects)
- Always check `isinstance(capability, dict)` before accessing
- Use `capability.get("id")` for dict access
- Bug fix from 2025-12-03 after testing with real API

**API Client retry logic**:
- Single retry on 401 with token refresh
- No retry on other errors
- User-Agent header included in all requests

**Visualization exports**:
- CSV: Long format (timestamp, device_id, device_name, metric, value)
- JSON: Structured with device metadata + measurements array
- HTML: Interactive Plotly charts with zoom/pan/hover

### Project Status

**Current**: Phase 7 Complete (CLI with smart resolution)
**Test count**: 164/164 passing
**Python version**: 3.11+
**Status**: Production-ready CLI tool

All planned phases complete. Future enhancements could include web dashboard, advanced analytics, or multi-account support.
