# Testing Guide

## Overview

The tibber-explorer test suite contains **261 tests** organized into **14 test files**, with comprehensive coverage of CLI commands, API clients, data persistence, visualization, and real I/O operations.

**Test Execution Time**: 3.07 seconds (full suite)

## Quick Start

```bash
# Run all tests
pytest

# Run with verbose output
pytest -v

# Run with coverage report
pytest --cov=src/tibber_explorer --cov-report=html

# Run integration tests only
pytest tests/integration/ -v

# Skip integration tests
pytest -m "not integration"

# Run specific test file
pytest tests/test_cli.py -v

# Run specific test
pytest tests/test_cli.py::test_cli_entry_point_exists -v
```

## Test Organization

### Test Categories

The test suite is organized into the following categories:

#### 1. CLI Command Tests (70 tests)
**Location**: `tests/test_cli.py` (556 lines)

Tests core CLI functionality including:
- Entry point verification
- Config commands (`config show`)
- Auth commands (`auth status`, `auth login`, `auth logout`, `auth refresh`)
- Homes commands (`homes list`)
- Devices commands (`devices list`)
- Data commands (`data export`)
- Viz commands (`viz plot`)

**Pattern**: Uses `CliRunner` with mocked API and filesystem

#### 2. CLI Flag Validation Tests (27 tests)
**Location**: `tests/test_cli_flag_validation.py` (607 lines)

Comprehensive parameterized tests for all flag combinations:
- Export command: 8 tests (7 valid, 1 invalid)
- Stats command: 8 tests (7 valid, 1 invalid)
- Monitor command: 4 tests (2 valid, 2 invalid)
- Viz plot command: 5 tests (2 valid, 3 invalid)
- Regression tests: 2 tests (export --all, stats --all bugs)

**Pattern**: Parameterized tests with `@pytest.mark.parametrize`

**Key Learning**: Tests ensure flag combinations either work correctly or fail with helpful error messages.

#### 3. CLI Error Handling Tests (28 tests)
**Location**: `tests/test_cli_error_handling.py` (593 lines)

Tests error paths with user-friendly messages:
- API errors (10 tests): HTTP 401/403/404/500/503, timeout, connection
- Database errors (3 tests): locked DB, query failure, empty results
- File I/O errors (6 tests): permission denied, disk full, file not found
- Auth errors (3 tests): missing token, expired token, invalid token
- Validation errors (4 tests): home/device not found, no data
- Ambiguous input (2 tests): ambiguous home/device resolution

**Pattern**: Parameterized error scenarios with expected error messages

#### 4. CLI Output Validation Tests (17 tests)
**Location**: `tests/test_cli_output_validation.py` (651 lines)

Validates exported files and time filtering:
- CSV export (5 tests): parseability, correct data, special characters
- JSON export (3 tests): valid JSON, correct structure, empty data
- Time filtering (7 tests): --start, --end, both filters, invalid format
- HTML visualization (2 tests): file creation, invalid metric

**Pattern**: Real file operations with validation using csv/json modules

#### 5. Integration Tests (26 tests)
**Location**: `tests/integration/` directory

##### Database Operations (13 tests)
**File**: `tests/integration/test_database_operations.py` (284 lines)

Real SQLite database operations:
- Home/device/measurement CRUD
- Time-based filtering
- Foreign key constraints
- Multiple devices/measurements
- Database persistence

##### File Operations (13 tests)
**File**: `tests/integration/test_file_operations.py` (339 lines)

Real file I/O operations:
- CSV/JSON export validation
- Special character handling
- Unicode support
- HTML visualization
- File permissions

**Pattern**: Uses `tmp_path` fixture for isolated file system operations

#### 6. Component Tests

**API Client** (`tests/test_client.py`, 217 lines, 9 tests)
- HTTP request handling
- Token refresh on 401
- Error handling

**Data Persistence** (`tests/test_persistence.py`, 370 lines, 17 tests)
- SQLite operations
- Schema management
- Query filtering

**Monitoring** (`tests/test_monitoring.py`, 352 lines, 11 tests)
- Adaptive polling
- Change detection
- Device monitoring

**Visualization** (`tests/test_visualization.py`, 412 lines, 19 tests)
- CSV/JSON export
- Plotly charts
- Statistics calculation

**ID Resolution** (`tests/test_id_resolution.py`, 325 lines)
- Fuzzy home/device/metric matching
- Ambiguous input handling

**CLI Utils** (`tests/test_cli_utils.py`, 190 lines)
- Helper function tests

**Stats** (`tests/test_stats.py`, 234 lines)
- Statistical calculations

**Models** (`tests/test_models.py`, 174 lines, 12 tests)
- Pydantic model validation

## Test Patterns

### 1. Mocking API Responses

```python
@pytest.fixture
def mock_api_with_homes():
    with patch("tibber_explorer.cli.TibberAPIClient") as mock_api_class:
        mock_api = MagicMock()
        mock_homes = [Home(id="home-123", name="Test Home")]
        mock_api.get_homes.return_value = mock_homes
        mock_api_class.return_value = mock_api
        yield mock_api
```

### 2. Parameterized Tests

```python
@pytest.mark.parametrize(
    "input,expected_output,should_succeed",
    [
        ("valid_input", "expected", True),
        ("invalid_input", "error_msg", False),
    ],
)
def test_something(input, expected_output, should_succeed):
    # Test implementation
```

### 3. Integration Tests with Real I/O

```python
def test_database_round_trip(integration_db, sample_home):
    # Save to real database
    integration_db.save_home(sample_home)

    # Query back
    retrieved = integration_db.get_all_homes()

    assert len(retrieved) == 1
    assert retrieved[0].id == sample_home.id
```

## Running Tests by Category

### Run by Directory

```bash
# Integration tests
pytest tests/integration/ -v

# Unit tests (all except integration)
pytest tests/ --ignore=tests/integration/ -v
```

### Run by Pytest Marks

```bash
# Integration tests only
pytest -m integration -v

# Skip integration tests
pytest -m "not integration" -v

# Unit tests only
pytest -m unit -v
```

## Test Fixtures

### Common Fixtures (tests/conftest.py)

- `runner`: Click CLI test runner
- `tmp_path`: Temporary directory for file operations (pytest built-in)
- `mock_config`: Mocked configuration
- `mock_token_manager`: Mocked token management
- `mock_api_with_homes`: API client with test data

### Integration Fixtures (tests/integration/conftest.py)

- `integration_db`: Real SQLite database with schema
- `integration_output_dir`: Temporary output directory
- `populated_db`: Database pre-loaded with test data
- `sample_home`: Test home fixture
- `sample_device`: Test device fixture
- `sample_measurements`: 72 test measurements (3 days hourly)

## Coverage Goals

Current coverage by area:

| Area | Coverage | Notes |
|------|----------|-------|
| CLI Commands | 100% | All commands tested |
| Flag Validation | 100% | All flag combinations tested |
| Error Handling | 100% | All error paths tested |
| Output Formats | 100% | CSV, JSON, HTML validated |
| API Client | 95% | Core functionality covered |
| Persistence | 95% | CRUD operations covered |
| Integration | 90% | Real I/O operations validated |

## Adding New Tests

### 1. For New CLI Commands

Add tests to `tests/test_cli.py`:

```python
def test_new_command_basic_functionality(runner, mock_api_with_homes):
    """Test basic functionality of new command."""
    result = runner.invoke(cli, ["new-command", "arg"])
    assert result.exit_code == 0
    assert "expected output" in result.output
```

### 2. For Flag Combinations

Add parameterized tests to `tests/test_cli_flag_validation.py`:

```python
@pytest.mark.parametrize(
    "flags,should_succeed,error_fragment",
    [
        (["--flag1"], True, None),
        (["--flag1", "--flag2"], False, "conflict"),
    ],
)
def test_new_command_flags(runner, mock_api, flags, should_succeed, error_fragment):
    """Test flag combinations for new command."""
    cmd = ["new-command"] + flags
    result = runner.invoke(cli, cmd)

    if should_succeed:
        assert result.exit_code == 0
    else:
        assert result.exit_code != 0
        assert error_fragment in result.output.lower()
```

### 3. For Error Handling

Add error scenarios to `tests/test_cli_error_handling.py`:

```python
def test_new_command_handles_api_error(runner, mock_context):
    """Test that new command handles API errors gracefully."""
    mock_context.get_api_client.side_effect = requests.HTTPError("500 Server Error")

    result = runner.invoke(cli, ["new-command"])

    assert result.exit_code != 0
    assert "server error" in result.output.lower()
```

### 4. For Integration Tests

Add real I/O tests to appropriate file in `tests/integration/`:

```python
def test_new_feature_with_real_database(integration_db, sample_data):
    """Test new feature with real database operations."""
    # Perform real database operations
    integration_db.save_something(sample_data)

    # Verify with real query
    result = integration_db.get_something()

    assert result is not None
```

## Test Guidelines

### Do's

✅ **Use descriptive test names**: `test_export_all_without_home_id_shows_helpful_error`
✅ **Test happy path and error paths**: Both success and failure cases
✅ **Use parameterized tests**: For testing multiple similar scenarios
✅ **Mock external dependencies**: API calls, file system (except integration tests)
✅ **Assert on behavior**: Not implementation details
✅ **Write regression tests**: For bugs that were fixed
✅ **Document test purpose**: Use docstrings for complex tests

### Don'ts

❌ **Don't test implementation details**: Test public API, not internals
❌ **Don't duplicate tests**: Use parameterization instead
❌ **Don't write brittle tests**: Avoid hard-coding irrelevant details
❌ **Don't skip error cases**: Error paths are critical
❌ **Don't forget edge cases**: Empty inputs, special characters, Unicode
❌ **Don't use sleep()**: Mock time or use proper async testing

## Debugging Failed Tests

### View Detailed Output

```bash
# Show full traceback
pytest -v --tb=long

# Show captured output
pytest -v -s

# Run single failing test
pytest tests/test_file.py::test_function -v -s
```

### Common Issues

**Issue**: Test passes locally but fails in CI
- Check for file path assumptions (use `tmp_path`)
- Check for time/timezone dependencies
- Check for missing test data

**Issue**: Integration test creates leftover files
- Use `tmp_path` fixture for all file operations
- Check that database connections are closed properly

**Issue**: Flaky test (sometimes passes, sometimes fails)
- Check for race conditions
- Check for shared mutable state between tests
- Check for time-dependent assertions

## Performance

| Test Category | Count | Time | Tests/sec |
|--------------|-------|------|-----------|
| Unit Tests | 235 | 2.76s | 85 |
| Integration Tests | 26 | 0.31s | 84 |
| **Total** | **261** | **3.07s** | **85** |

Tests are optimized for fast execution:
- Unit tests use mocks (no real I/O)
- Integration tests use `tmp_path` (in-memory or tmpfs)
- Parameterized tests run efficiently
- No unnecessary sleeps or waits

## Continuous Integration

The test suite is designed to run in CI with:
- Deterministic results (no flaky tests)
- Fast execution (~3 seconds)
- Clear failure messages
- No external dependencies

## Key Learnings

### From Real Bugs Found

1. **Flag validation is critical**: `export --all` bug caught by comprehensive flag tests
2. **Mock where used, not where defined**: Patch `cli.resolve_device`, not `cli_utils.resolve_device`
3. **Integration tests find API misunderstandings**: 4 API quirks discovered by integration tests
4. **Error messages matter**: Users see error messages, not stack traces

### From Test Development

1. **Parameterization is efficient**: 27 flag tests in 0.34s
2. **Real I/O is fast**: 26 integration tests in 0.31s
3. **Click has specific error patterns**: Use "Usage" not "missing"
4. **Side effects override return values**: Set to None before changing mock

## References

- [Pytest Documentation](https://docs.pytest.org/)
- [Click Testing Documentation](https://click.palletsprojects.com/en/latest/testing/)
- [Test Overhaul Progress](.tasks/test-overhaul-progress.md) - Detailed implementation history
