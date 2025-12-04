"""Data persistence layer using SQLite."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from tibber_explorer.models import (
    Device,
    DeviceInfo,
    HistoricalDataPoint,
    Home,
)


class Database:
    """SQLite database for storing Tibber data."""

    def __init__(self, db_path: Path) -> None:
        """Initialize database connection.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.connection: sqlite3.Connection | None = None

    def _get_connection(self) -> sqlite3.Connection:
        """Get or create database connection with foreign keys enabled."""
        if self.connection is None:
            # Allow connection to be used across threads (needed for TUI monitoring)
            self.connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self.connection.execute("PRAGMA foreign_keys = ON")
        return self.connection

    def initialize(self) -> None:
        """Create database schema with all tables and indexes."""
        conn = self._get_connection()
        cursor = conn.cursor()

        # Create homes table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS homes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Create devices table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY,
                home_id TEXT NOT NULL,
                name TEXT NOT NULL,
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (home_id) REFERENCES homes(id)
            )
        """)

        # Create device_attributes table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS device_attributes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(device_id, key),
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
        """)

        # Create device_capabilities table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS device_capabilities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                name TEXT NOT NULL,
                value TEXT,
                unit TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(device_id, name),
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
        """)

        # Create measurements table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                timestamp TIMESTAMP NOT NULL,
                measurement_values TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices(id)
            )
        """)

        # Create index for efficient time-series queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_measurements_device_timestamp
            ON measurements(device_id, timestamp)
        """)

        conn.commit()

    def save_home(self, home: Home) -> None:
        """Save or update a home.

        Args:
            home: Home model to save
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO homes (id, name, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                updated_at = CURRENT_TIMESTAMP
            """,
            (home.id, home.name),
        )

        conn.commit()

    def get_home(self, home_id: str) -> Home | None:
        """Get a home by ID.

        Args:
            home_id: Home ID to retrieve

        Returns:
            Home model or None if not found
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id, name FROM homes WHERE id = ?",
            (home_id,),
        )

        row = cursor.fetchone()
        if row is None:
            return None

        return Home(id=row[0], name=row[1])

    def get_all_homes(self) -> list[Home]:
        """Get all homes.

        Returns:
            List of all homes
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT id, name FROM homes ORDER BY name")

        return [Home(id=row[0], name=row[1]) for row in cursor.fetchall()]

    def save_device(self, home_id: str, device: Device) -> None:
        """Save or update a device.

        Args:
            home_id: Home ID the device belongs to
            device: Device model to save
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        # Save device
        cursor.execute(
            """
            INSERT INTO devices (id, home_id, name, brand, model, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                home_id = excluded.home_id,
                name = excluded.name,
                brand = excluded.brand,
                model = excluded.model,
                updated_at = CURRENT_TIMESTAMP
            """,
            (device.id, home_id, device.name, device.brand, device.model),
        )

        conn.commit()

    def get_device(self, home_id: str, device_id: str) -> Device | None:
        """Get a device by ID.

        Args:
            home_id: Home ID (for consistency, not enforced in query)
            device_id: Device ID to retrieve

        Returns:
            Device model or None if not found
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        # Get device
        cursor.execute(
            "SELECT id, name, brand, model FROM devices WHERE id = ?",
            (device_id,),
        )

        row = cursor.fetchone()
        if row is None:
            return None

        device_id_db, name, brand, model = row

        return Device(
            id=device_id_db,
            info=DeviceInfo(
                name=name,
                brand=brand,
                model=model,
            ),
        )

    def get_devices_for_home(self, home_id: str) -> list[Device]:
        """Get all devices for a home.

        Args:
            home_id: Home ID

        Returns:
            List of devices for the home
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id FROM devices WHERE home_id = ? ORDER BY name",
            (home_id,),
        )

        device_ids = [row[0] for row in cursor.fetchall()]

        # Get full device data for each
        devices = []
        for device_id in device_ids:
            device = self.get_device(home_id, device_id)
            if device is not None:
                devices.append(device)

        return devices

    def save_measurements(self, device_id: str, measurements: list[HistoricalDataPoint]) -> None:
        """Save historical measurements for a device.

        Args:
            device_id: Device ID
            measurements: List of historical data points to save
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        for point in measurements:
            cursor.execute(
                """
                INSERT INTO measurements (device_id, timestamp, measurement_values)
                VALUES (?, ?, ?)
                """,
                (
                    device_id,
                    point.timestamp.isoformat(),
                    json.dumps(point.values),
                ),
            )

        conn.commit()

    def get_measurements(
        self,
        device_id: str,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int | None = None,
    ) -> list[HistoricalDataPoint]:
        """Get historical measurements for a device within a time range.

        Args:
            device_id: Device ID
            start_time: Start of time range (inclusive), None for all
            end_time: End of time range (inclusive), None for all
            limit: Maximum number of results to return

        Returns:
            List of historical data points in chronological order
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        # Build query based on whether time range is specified
        if start_time is not None and end_time is not None:
            query = """
                SELECT timestamp, measurement_values
                FROM measurements
                WHERE device_id = ?
                    AND timestamp >= ?
                    AND timestamp < ?
                ORDER BY timestamp ASC
            """
            params = [device_id, start_time.isoformat(), end_time.isoformat()]
        else:
            query = """
                SELECT timestamp, measurement_values
                FROM measurements
                WHERE device_id = ?
                ORDER BY timestamp ASC
            """
            params = [device_id]

        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)

        cursor.execute(query, params)

        return [
            HistoricalDataPoint(
                timestamp=datetime.fromisoformat(row[0]),
                values=json.loads(row[1]),
            )
            for row in cursor.fetchall()
        ]

    def close(self) -> None:
        """Close database connection."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None
