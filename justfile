# Python version
python := "python3"

# Virtual environment directory
venv := ".venv"

# Default: show available commands
@default:
    @just --list

# Check for required tools
_check:
    @command -v {{python}} >/dev/null || (echo "Error: {{python}} not found" && exit 1)
    @command -v git >/dev/null || (echo "Error: git not found" && exit 1)
    @test -d {{venv}} || (echo "Error: Virtual environment not found. Run 'just setup' first." && exit 1)

# Create virtual environment and install dependencies
setup:
    {{python}} -m venv {{venv}}
    {{venv}}/bin/pip install --upgrade pip
    {{venv}}/bin/pip install -e ".[dev,viz]"

# Run tests
test: _check
    {{venv}}/bin/pytest tests/ -v

# Run tests with coverage
test-cov: _check
    {{venv}}/bin/pytest tests/ --cov=src/tibber_explorer --cov-report=html --cov-report=term

# Format and lint code
lint: _check
    {{venv}}/bin/ruff format src/ tests/
    {{venv}}/bin/ruff check --fix src/ tests/

# Run CLI in development mode
dev *args: _check
    {{venv}}/bin/python -m tibber_explorer {{args}}
