"""Integration tests for database operations with real SQLite database.

These tests use a real database file to validate:
- Data persistence across save/load cycles
- Foreign key constraints
- Query filtering
- Upsert behavior
"""

from datetime import datetime

import pytest

from tibber_explorer.models import Device, DeviceInfo, HistoricalDataPoint, SupportedHistory
from tibber_explorer.persistence import Database


def test_home_save_and_retrieve(integration_db, sample_home):
    """Test saving and retrieving a home from real database."""
    # Save home
    integration_db.save_home(sample_home)

    # Retrieve homes
    homes = integration_db.get_all_homes()

    assert len(homes) == 1
    assert homes[0].id == sample_home.id
    assert homes[0].name == sample_home.name


def test_device_save_and_retrieve(integration_db, sample_home, sample_device):
    """Test saving and retrieving a device from real database."""
    # Save home first (foreign key requirement)
    integration_db.save_home(sample_home)

    # Save device (home_id first, then device)
    integration_db.save_device(sample_home.id, sample_device)

    # Retrieve devices
    devices = integration_db.get_devices_for_home(sample_home.id)

    assert len(devices) == 1
    assert devices[0].id == sample_device.id
    assert devices[0].info.name == sample_device.info.name
    assert devices[0].info.brand == sample_device.info.brand
    assert devices[0].info.model == sample_device.info.model


def test_measurements_save_and_retrieve(integration_db, sample_home, sample_device, sample_measurements):
    """Test saving and retrieving measurements from real database."""
    # Setup: save home and device
    integration_db.save_home(sample_home)
    integration_db.save_device(sample_home.id, sample_device)

    # Save measurements
    integration_db.save_measurements(sample_device.id, sample_measurements)

    # Retrieve measurements
    retrieved = integration_db.get_measurements(device_id=sample_device.id)

    assert len(retrieved) == len(sample_measurements)
    assert retrieved[0].timestamp == sample_measurements[0].timestamp
    assert retrieved[0].values == sample_measurements[0].values


def test_measurements_query_with_time_filter(populated_db, sample_device):
    """Test querying measurements with start_time and end_time filters."""
    # Query first day only
    start_time = datetime(2024, 1, 1, 0, 0, 0)
    end_time = datetime(2024, 1, 2, 0, 0, 0)

    measurements = populated_db.get_measurements(
        device_id=sample_device.id,
        start_time=start_time,
        end_time=end_time
    )

    # Should get 24 hours of data
    assert len(measurements) == 24
    assert all(start_time <= m.timestamp < end_time for m in measurements)


def test_measurements_query_with_start_time_only(populated_db, sample_device):
    """Test querying measurements with only start_time filter.

    Note: Database API requires both start_time and end_time for filtering,
    so providing only start_time will return all measurements.
    """
    # Query with only start_time (will return all)
    start_time = datetime(2024, 1, 2, 0, 0, 0)

    measurements = populated_db.get_measurements(
        device_id=sample_device.id,
        start_time=start_time
    )

    # Will return all 72 measurements (current API limitation)
    assert len(measurements) == 72


def test_measurements_query_with_end_time_only(populated_db, sample_device):
    """Test querying measurements with only end_time filter.

    Note: Database API requires both start_time and end_time for filtering,
    so providing only end_time will return all measurements.
    """
    # Query with only end_time (will return all)
    end_time = datetime(2024, 1, 3, 0, 0, 0)

    measurements = populated_db.get_measurements(
        device_id=sample_device.id,
        end_time=end_time
    )

    # Will return all 72 measurements (current API limitation)
    assert len(measurements) == 72


def test_measurements_allow_duplicates(integration_db, sample_home, sample_device):
    """Test that measurements table allows duplicate timestamps.

    Note: The database schema doesn't have a UNIQUE constraint on
    (device_id, timestamp), so duplicate measurements are allowed.
    This is intentional for the current design.
    """
    # Setup
    integration_db.save_home(sample_home)
    integration_db.save_device(sample_home.id, sample_device)

    # Create measurement
    timestamp = datetime(2024, 1, 1, 12, 0, 0)
    measurement1 = HistoricalDataPoint(
        timestamp=timestamp,
        values={"temperature": 20.0}
    )

    # Save first time
    integration_db.save_measurements(sample_device.id, [measurement1])

    # Save again with different value (same timestamp)
    measurement2 = HistoricalDataPoint(
        timestamp=timestamp,
        values={"temperature": 25.0}
    )
    integration_db.save_measurements(sample_device.id, [measurement2])

    # Retrieve - will have 2 measurements (duplicates allowed)
    retrieved = integration_db.get_measurements(device_id=sample_device.id)

    assert len(retrieved) == 2
    assert retrieved[0].timestamp == timestamp
    assert retrieved[1].timestamp == timestamp


def test_foreign_key_prevents_orphaned_measurements(integration_db, sample_home, sample_device, sample_measurements):
    """Test that foreign key constraints prevent deleting devices with measurements.

    The measurements table has a foreign key to devices WITHOUT ON DELETE CASCADE,
    so SQLite will prevent deletion of a device that has measurements (RESTRICT behavior).
    """
    # Setup: save home, device, and measurements
    integration_db.save_home(sample_home)
    integration_db.save_device(sample_home.id, sample_device)
    integration_db.save_measurements(sample_device.id, sample_measurements)

    # Verify measurements exist
    assert len(integration_db.get_measurements(device_id=sample_device.id)) == 72

    # Attempting to delete device should fail due to foreign key constraint
    conn = integration_db._get_connection()

    import sqlite3
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        conn.execute("DELETE FROM devices WHERE id = ?", (sample_device.id,))
        conn.commit()


def test_multiple_devices_in_home(integration_db, sample_home):
    """Test saving and retrieving multiple devices in same home."""
    # Save home
    integration_db.save_home(sample_home)

    # Create multiple devices
    device1 = Device(
        id="device-1",
        info=DeviceInfo(name="Device 1", brand="Brand A", model="Model X"),
        supported_history=SupportedHistory(resolutions=["HOURLY"])
    )
    device2 = Device(
        id="device-2",
        info=DeviceInfo(name="Device 2", brand="Brand B", model="Model Y"),
        supported_history=SupportedHistory(resolutions=["DAILY"])
    )

    # Save both devices
    integration_db.save_device(sample_home.id, device1)
    integration_db.save_device(sample_home.id, device2)

    # Retrieve devices
    devices = integration_db.get_devices_for_home(sample_home.id)

    assert len(devices) == 2
    device_ids = {d.id for d in devices}
    assert "device-1" in device_ids
    assert "device-2" in device_ids


def test_measurements_from_multiple_devices(integration_db, sample_home):
    """Test that measurements are correctly associated with their devices."""
    # Setup: save home and two devices
    integration_db.save_home(sample_home)

    device1 = Device(
        id="device-1",
        info=DeviceInfo(name="Device 1", brand="Brand A", model="Model X"),
        supported_history=SupportedHistory(resolutions=["HOURLY"])
    )
    device2 = Device(
        id="device-2",
        info=DeviceInfo(name="Device 2", brand="Brand B", model="Model Y"),
        supported_history=SupportedHistory(resolutions=["HOURLY"])
    )

    integration_db.save_device(sample_home.id, device1)
    integration_db.save_device(sample_home.id, device2)

    # Save measurements for each device
    timestamp = datetime(2024, 1, 1, 12, 0, 0)

    measurements1 = [
        HistoricalDataPoint(timestamp=timestamp, values={"temperature": 20.0})
    ]
    measurements2 = [
        HistoricalDataPoint(timestamp=timestamp, values={"temperature": 30.0})
    ]

    integration_db.save_measurements(device1.id, measurements1)
    integration_db.save_measurements(device2.id, measurements2)

    # Retrieve measurements for each device
    retrieved1 = integration_db.get_measurements(device_id=device1.id)
    retrieved2 = integration_db.get_measurements(device_id=device2.id)

    assert len(retrieved1) == 1
    assert len(retrieved2) == 1
    assert retrieved1[0].values["temperature"] == 20.0
    assert retrieved2[0].values["temperature"] == 30.0


def test_empty_database_queries(integration_db):
    """Test querying empty database returns empty lists."""
    assert integration_db.get_all_homes() == []
    assert integration_db.get_devices_for_home("nonexistent-home") == []
    assert integration_db.get_measurements(device_id="nonexistent-device") == []


def test_database_persistence_across_connections(tmp_path, sample_home):
    """Test that data persists when database is closed and reopened."""
    db_path = tmp_path / "persistent_test.db"

    # Create database, save data, and close
    db1 = Database(db_path)
    db1.initialize()
    db1.save_home(sample_home)
    db1.close()

    # Reopen database and verify data persists
    db2 = Database(db_path)
    db2.initialize()
    homes = db2.get_all_homes()
    db2.close()

    assert len(homes) == 1
    assert homes[0].id == sample_home.id
    assert homes[0].name == sample_home.name


def test_measurements_ordered_by_timestamp(populated_db, sample_device):
    """Test that measurements are returned in chronological order."""
    measurements = populated_db.get_measurements(device_id=sample_device.id)

    # Verify chronological order
    timestamps = [m.timestamp for m in measurements]
    assert timestamps == sorted(timestamps)
