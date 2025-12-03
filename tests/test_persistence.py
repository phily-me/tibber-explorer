"""Tests for data persistence layer."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.conftest import create_test_device
from tibber_explorer.models import (
    HistoricalDataPoint,
    Home,
)
from tibber_explorer.persistence import Database


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Create a temporary database path."""
    return tmp_path / "test.db"


@pytest.fixture
def database(db_path: Path) -> Database:
    """Create a fresh database for each test."""
    db = Database(db_path)
    db.initialize()
    yield db
    db.close()


def test_database_initialization_creates_tables(db_path: Path) -> None:
    """Test that database initialization creates all required tables."""
    db = Database(db_path)
    db.initialize()

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check all tables exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = {row[0] for row in cursor.fetchall()}

    assert "homes" in tables
    assert "devices" in tables
    assert "device_attributes" in tables
    assert "device_capabilities" in tables
    assert "measurements" in tables

    conn.close()
    db.close()


def test_save_and_get_home(database: Database) -> None:
    """Test saving and retrieving a home."""
    home = Home(id="home123", name="My Home")

    database.save_home(home)
    retrieved = database.get_home("home123")

    assert retrieved is not None
    assert retrieved.id == "home123"
    assert retrieved.name == "My Home"


def test_get_home_returns_none_when_not_found(database: Database) -> None:
    """Test that get_home returns None for non-existent home."""
    result = database.get_home("nonexistent")
    assert result is None


def test_save_home_updates_existing(database: Database) -> None:
    """Test that saving a home with same ID updates the existing record."""
    home1 = Home(id="home123", name="Old Name")
    home2 = Home(id="home123", name="New Name")

    database.save_home(home1)
    database.save_home(home2)

    retrieved = database.get_home("home123")
    assert retrieved is not None
    assert retrieved.name == "New Name"


def test_get_all_homes(database: Database) -> None:
    """Test retrieving all homes."""
    home1 = Home(id="home1", name="Home 1")
    home2 = Home(id="home2", name="Home 2")

    database.save_home(home1)
    database.save_home(home2)

    homes = database.get_all_homes()
    assert len(homes) == 2
    assert {h.id for h in homes} == {"home1", "home2"}


def test_save_and_get_device(database: Database) -> None:
    """Test saving and retrieving a device."""
    # First save the home
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device = create_test_device(
        device_id="device456",
        name="Smart Sensor",
        brand="Tibber",
        model="Pulse",
    )

    database.save_device("home123", device)
    retrieved = database.get_device("home123", "device456")

    assert retrieved is not None
    assert retrieved.id == "device456"
    assert retrieved.name == "Smart Sensor"
    assert retrieved.brand == "Tibber"
    assert retrieved.model == "Pulse"


def test_get_device_returns_none_when_not_found(database: Database) -> None:
    """Test that get_device returns None for non-existent device."""
    result = database.get_device("home123", "nonexistent")
    assert result is None


def test_save_device_updates_existing(database: Database) -> None:
    """Test that saving a device with same ID updates the existing record."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device1 = create_test_device(
        device_id="device456", name="Old Name", brand="Tibber", model="Pulse"
    )
    device2 = create_test_device(
        device_id="device456", name="New Name", brand="Tibber", model="Pulse Pro"
    )

    database.save_device("home123", device1)
    database.save_device("home123", device2)

    retrieved = database.get_device("home123", "device456")
    assert retrieved is not None
    assert retrieved.name == "New Name"
    assert retrieved.model == "Pulse Pro"


def test_get_devices_for_home(database: Database) -> None:
    """Test retrieving all devices for a home."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device1 = create_test_device(
        device_id="device1", name="Device 1", brand="Tibber", model="Model 1"
    )
    device2 = create_test_device(
        device_id="device2", name="Device 2", brand="Tibber", model="Model 2"
    )

    database.save_device("home123", device1)
    database.save_device("home123", device2)

    devices = database.get_devices_for_home("home123")
    assert len(devices) == 2
    assert {d.id for d in devices} == {"device1", "device2"}


def test_save_measurements(database: Database) -> None:
    """Test saving historical measurements."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device = create_test_device(
        device_id="device456", name="Smart Sensor", brand="Tibber", model="Pulse"
    )
    database.save_device("home123", device)

    now = datetime.now(UTC)
    measurements = [
        HistoricalDataPoint(
            timestamp=now - timedelta(hours=2),
            values={"power": 1500.0, "voltage": 230.0},
        ),
        HistoricalDataPoint(
            timestamp=now - timedelta(hours=1),
            values={"power": 1600.0, "voltage": 231.0},
        ),
        HistoricalDataPoint(
            timestamp=now,
            values={"power": 1550.0, "voltage": 230.5},
        ),
    ]

    database.save_measurements("device456", measurements)

    # Verify measurements were saved
    retrieved = database.get_measurements(
        "device456",
        start_time=now - timedelta(hours=3),
        end_time=now + timedelta(hours=1),
    )

    assert len(retrieved) == 3


def test_get_measurements_filters_by_time_range(database: Database) -> None:
    """Test that get_measurements filters by time range correctly."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device = create_test_device(
        device_id="device456", name="Smart Sensor", brand="Tibber", model="Pulse"
    )
    database.save_device("home123", device)

    base_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    measurements = [
        HistoricalDataPoint(
            timestamp=base_time + timedelta(hours=i),
            values={"power": 1000.0 + i * 100},
        )
        for i in range(5)
    ]

    database.save_measurements("device456", measurements)

    # Query for middle 3 measurements
    retrieved = database.get_measurements(
        "device456",
        start_time=base_time + timedelta(hours=1),
        end_time=base_time + timedelta(hours=4),
    )

    assert len(retrieved) == 3
    assert retrieved[0].timestamp == base_time + timedelta(hours=1)
    assert retrieved[2].timestamp == base_time + timedelta(hours=3)


def test_get_measurements_returns_chronological_order(database: Database) -> None:
    """Test that measurements are returned in chronological order."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device = create_test_device(
        device_id="device456", name="Smart Sensor", brand="Tibber", model="Pulse"
    )
    database.save_device("home123", device)

    now = datetime.now(UTC)
    # Insert in random order
    measurements = [
        HistoricalDataPoint(timestamp=now, values={"power": 3000.0}),
        HistoricalDataPoint(timestamp=now - timedelta(hours=2), values={"power": 1000.0}),
        HistoricalDataPoint(timestamp=now - timedelta(hours=1), values={"power": 2000.0}),
    ]

    database.save_measurements("device456", measurements)

    retrieved = database.get_measurements(
        "device456",
        start_time=now - timedelta(hours=3),
        end_time=now + timedelta(hours=1),
    )

    # Should be in chronological order
    assert len(retrieved) == 3
    assert retrieved[0].values["power"] == 1000.0
    assert retrieved[1].values["power"] == 2000.0
    assert retrieved[2].values["power"] == 3000.0


def test_get_measurements_with_limit(database: Database) -> None:
    """Test that get_measurements respects limit parameter."""
    home = Home(id="home123", name="My Home")
    database.save_home(home)

    device = create_test_device(
        device_id="device456", name="Smart Sensor", brand="Tibber", model="Pulse"
    )
    database.save_device("home123", device)

    base_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    measurements = [
        HistoricalDataPoint(
            timestamp=base_time + timedelta(hours=i),
            values={"power": 1000.0 + i * 100},
        )
        for i in range(10)
    ]

    database.save_measurements("device456", measurements)

    # Query with limit
    retrieved = database.get_measurements(
        "device456",
        start_time=base_time,
        end_time=base_time + timedelta(hours=10),
        limit=5,
    )

    assert len(retrieved) == 5
    # Should get first 5 measurements
    assert retrieved[0].values["power"] == 1000.0
    assert retrieved[4].values["power"] == 1400.0


def test_get_measurements_returns_empty_list_when_no_data(database: Database) -> None:
    """Test that get_measurements returns empty list when no data exists."""
    result = database.get_measurements(
        "nonexistent",
        start_time=datetime.now(UTC) - timedelta(hours=1),
        end_time=datetime.now(UTC),
    )
    assert result == []


def test_foreign_key_constraint_prevents_orphan_devices(db_path: Path) -> None:
    """Test that foreign key constraint prevents saving device without home."""
    db = Database(db_path)
    db.initialize()

    device = create_test_device(
        device_id="device456", name="Orphan Device", brand="Tibber", model="Pulse"
    )

    # Should raise error when trying to save device without home
    with pytest.raises(sqlite3.IntegrityError):
        db.save_device("nonexistent_home", device)

    db.close()


def test_foreign_key_constraint_prevents_orphan_measurements(
    db_path: Path,
) -> None:
    """Test that foreign key constraint prevents saving measurements without device."""
    db = Database(db_path)
    db.initialize()

    measurements = [
        HistoricalDataPoint(
            timestamp=datetime.now(UTC),
            values={"power": 1500.0},
        )
    ]

    # Should raise error when trying to save measurements without device
    with pytest.raises(sqlite3.IntegrityError):
        db.save_measurements("nonexistent_device", measurements)

    db.close()


def test_database_indexes_exist(db_path: Path) -> None:
    """Test that required indexes are created for query performance."""
    db = Database(db_path)
    db.initialize()

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check indexes exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='index' ORDER BY name")
    indexes = {row[0] for row in cursor.fetchall()}

    # Should have index on measurements (device_id, timestamp)
    assert "idx_measurements_device_timestamp" in indexes

    conn.close()
    db.close()
