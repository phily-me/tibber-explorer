# Development Guide

## Available Commands

```bash
just setup      # Create venv and install dependencies
just test       # Run tests
just test-cov   # Run tests with coverage report
just lint       # Run linter
just fmt        # Format code
just typecheck  # Run type checker
just check      # Run all quality checks (lint + typecheck + test)
just clean      # Clean build artifacts
```

## Project Structure

```
tibber-explorer/
├── src/
│   └── tibber_explorer/
│       ├── __init__.py
│       ├── config.py          # Configuration management
│       └── auth.py            # OAuth2 authentication with PKCE
├── tests/
│   ├── __init__.py
│   ├── test_config.py
│   └── test_auth.py
├── docs/                      # Documentation
├── .tasks/                    # Project tracking
└── pyproject.toml
```

## Testing

All code should have corresponding tests. We follow TDD principles:

1. Write failing tests first
2. Implement minimal code to pass tests
3. Refactor as needed

Run tests with:
```bash
just test       # Quick test run
just test-cov   # With coverage report
```

## Code Quality

Before committing, ensure all checks pass:

```bash
just check
```

This runs:
- Ruff linter
- mypy type checker
- Full test suite
