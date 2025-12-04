"""Fixtures for integration tests with real I/O operations."""

from datetime import datetime, timedelta

import pytest

from tibber_explorer.models import Device, DeviceInfo, HistoricalDataPoint, Home, SupportedHistory
from tibber_explorer.persistence import Database


@pytest.fixture
def integration_db(tmp_path):
    """Create a real SQLite database for testing.

    This fixture creates an actual database file and initializes the schema.
    Tests can perform real I/O operations against this database.
    """
    db_path = tmp_path / "test_tibber.db"
    db = Database(db_path)
    db.initialize()
    yield db
    db.close()


@pytest.fixture
def integration_output_dir(tmp_path):
    """Create a temporary output directory for file exports.

    This fixture provides a real directory where tests can write export files
    (CSV, JSON, HTML) and validate the output.
    """
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    yield output_dir


@pytest.fixture
def sample_home():
    """Create a sample Home for testing."""
    return Home(
        id="home-integration-test",
        name="Test Home"
    )


@pytest.fixture
def sample_device():
    """Create a sample Device for testing."""
    return Device(
        id="device-integration-test",
        info=DeviceInfo(
            name="Test Device",
            brand="Test Brand",
            model="Test Model"
        ),
        supported_history=SupportedHistory(
            resolutions=["HOURLY", "DAILY"]
        )
    )


@pytest.fixture
def sample_measurements():
    """Create sample measurements spanning multiple days.

    Returns 72 measurements (3 days × 24 hours) with multiple metrics.
    """
    measurements = []
    start_time = datetime(2024, 1, 1, 0, 0, 0)

    for hour in range(72):  # 3 days of hourly data
        timestamp = start_time + timedelta(hours=hour)

        # Create realistic-looking test data with some variation
        measurements.append(
            HistoricalDataPoint(
                timestamp=timestamp,
                values={
                    "temperature": 20.0 + (hour % 24) * 0.5,  # Varies by hour of day
                    "humidity": 45.0 + (hour % 12) * 2.0,
                    "battery_level": 100.0 - (hour * 0.1),  # Gradually decreases
                    "state_of_charge": 80.0 - (hour * 0.05),
                }
            )
        )

    return measurements


@pytest.fixture
def populated_db(integration_db, sample_home, sample_device, sample_measurements):
    """Create a database pre-populated with test data.

    This fixture provides a ready-to-use database with:
    - 1 home
    - 1 device
    - 72 measurements (3 days of hourly data)

    Useful for tests that need to query existing data.
    """
    # Save home
    integration_db.save_home(sample_home)

    # Save device (home_id first, then device)
    integration_db.save_device(sample_home.id, sample_device)

    # Save measurements
    integration_db.save_measurements(sample_device.id, sample_measurements)

    return integration_db
