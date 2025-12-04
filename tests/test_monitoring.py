"""Tests for real-time monitoring functionality."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from tests.conftest import create_test_device
from tibber_explorer.models import HistoricalDataPoint, HistoryResponse, PageInfo
from tibber_explorer.monitoring import DeviceMonitor, MonitorConfig


@pytest.fixture
def monitor_config():
    """Create a test monitor configuration."""
    return MonitorConfig(
        min_poll_interval=1,  # 1 second for testing
        max_poll_interval=10,  # 10 seconds max
        backoff_multiplier=2.0,  # Double interval on no change
    )


@pytest.fixture
def mock_api_client():
    """Create a mock API client."""
    client = MagicMock()
    return client


@pytest.fixture
def mock_database():
    """Create a mock database."""
    db = MagicMock()
    return db


@pytest.fixture
def sample_device():
    """Create a sample device for testing."""
    return create_test_device(
        device_id="device-123",
        name="Test Sensor",
        brand="TestBrand",
        model="Model-1",
    )


@pytest.fixture
def sample_history_response():
    """Create a sample history response."""
    return HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 22.5, "humidity": 45.0},
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )


def test_monitor_initialization_with_config(monitor_config, mock_api_client, mock_database):
    """Monitor can be initialized with configuration."""
    monitor = DeviceMonitor(
        api_client=mock_api_client,
        database=mock_database,
        config=monitor_config,
    )

    assert monitor.api_client == mock_api_client
    assert monitor.database == mock_database
    assert monitor.config == monitor_config


def test_poll_device_fetches_and_saves_new_measurements(
    monitor_config, mock_api_client, mock_database, sample_device, sample_history_response
):
    """Polling a device fetches history and saves new measurements."""
    home_id = "home-456"
    mock_api_client.get_device_history.return_value = sample_history_response

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)
    monitor.poll_device(home_id, sample_device)

    # Verify API was called
    mock_api_client.get_device_history.assert_called_once()
    call_kwargs = mock_api_client.get_device_history.call_args.kwargs
    assert call_kwargs["home_id"] == home_id
    assert call_kwargs["device_id"] == sample_device.id
    assert call_kwargs["cursor"] is None
    assert "since" in call_kwargs  # Should include since parameter

    # Verify measurements were saved
    mock_database.save_measurements.assert_called_once_with(
        device_id=sample_device.id,
        measurements=sample_history_response.data,
    )


def test_poll_device_detects_changes_in_measurements(
    monitor_config, mock_api_client, mock_database, sample_device
):
    """Polling detects when measurement values have changed."""
    home_id = "home-456"

    # First poll - initial data
    first_response = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 22.5},
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )

    # Second poll - changed data
    second_response = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 23.0},  # Changed!
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )

    mock_api_client.get_device_history.side_effect = [first_response, second_response]

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)

    # First poll
    changed = monitor.poll_device(home_id, sample_device)
    assert changed is True  # First poll always returns True (new data)

    # Second poll with change
    changed = monitor.poll_device(home_id, sample_device)
    assert changed is True  # Values changed


def test_poll_device_skips_unchanged_measurements(
    monitor_config, mock_api_client, mock_database, sample_device
):
    """Polling skips saving when measurements haven't changed."""
    home_id = "home-456"

    # Both polls return the same data
    response = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 22.5},
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )

    mock_api_client.get_device_history.return_value = response

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)

    # First poll - saves data
    changed = monitor.poll_device(home_id, sample_device)
    assert changed is True
    assert mock_database.save_measurements.call_count == 1

    # Second poll - same data, should not save
    changed = monitor.poll_device(home_id, sample_device)
    assert changed is False
    assert mock_database.save_measurements.call_count == 1  # Not called again


def test_polling_interval_increases_when_no_changes(monitor_config, mock_api_client, mock_database):
    """Polling interval increases when no changes are detected."""
    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)
    home_id = "home-456"
    device_id = "device-123"

    # Initial interval
    assert monitor.get_current_interval(home_id, device_id) == monitor_config.min_poll_interval

    # Report no change
    monitor.update_interval(home_id, device_id, changed=False)

    # Interval should increase by backoff multiplier
    expected = monitor_config.min_poll_interval * monitor_config.backoff_multiplier
    assert monitor.get_current_interval(home_id, device_id) == expected


def test_polling_interval_resets_on_change_detected(monitor_config, mock_api_client, mock_database):
    """Polling interval resets to minimum when changes are detected."""
    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)
    home_id = "home-456"
    device_id = "device-123"

    # Increase interval by reporting no changes
    monitor.update_interval(home_id, device_id, changed=False)
    monitor.update_interval(home_id, device_id, changed=False)

    # Interval should be higher now
    assert monitor.get_current_interval(home_id, device_id) > monitor_config.min_poll_interval

    # Report a change
    monitor.update_interval(home_id, device_id, changed=True)

    # Interval should reset to minimum
    assert monitor.get_current_interval(home_id, device_id) == monitor_config.min_poll_interval


def test_monitor_respects_max_polling_interval(monitor_config, mock_api_client, mock_database):
    """Polling interval never exceeds maximum configured value."""
    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)
    home_id = "home-456"
    device_id = "device-123"

    # Keep reporting no changes until we exceed max
    for _ in range(10):
        monitor.update_interval(home_id, device_id, changed=False)

    # Interval should be capped at max
    assert monitor.get_current_interval(home_id, device_id) <= monitor_config.max_poll_interval


def test_monitor_loop_can_be_stopped(monitor_config, mock_api_client, mock_database, sample_device):
    """Monitoring loop can be stopped gracefully."""
    home_id = "home-456"

    # Mock response
    response = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 22.5},
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )
    mock_api_client.get_device_history.return_value = response

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)

    # Start monitoring in a way that can be stopped
    poll_count = 0

    def count_polls(*args, **kwargs):
        nonlocal poll_count
        poll_count += 1
        if poll_count >= 2:
            monitor.stop()
        return False

    with patch.object(monitor, "poll_device", side_effect=count_polls):
        monitor.monitor_devices([(home_id, sample_device)])

    # Should have polled twice before stopping
    assert poll_count == 2


def test_monitor_handles_api_errors_gracefully(
    monitor_config, mock_api_client, mock_database, sample_device
):
    """Monitor continues operation even if API calls fail."""
    home_id = "home-456"
    mock_api_client.get_device_history.side_effect = Exception("API Error")

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)

    # Should not raise exception
    changed = monitor.poll_device(home_id, sample_device)

    # Should return False on error (no change detected)
    assert changed is False

    # Should not save measurements on error
    mock_database.save_measurements.assert_not_called()


def test_monitor_tracks_multiple_devices_independently(
    monitor_config, mock_api_client, mock_database
):
    """Monitor tracks polling intervals for multiple devices independently."""
    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)

    home_id = "home-456"
    device1_id = "device-1"
    device2_id = "device-2"

    # Both start at min interval
    assert monitor.get_current_interval(home_id, device1_id) == monitor_config.min_poll_interval
    assert monitor.get_current_interval(home_id, device2_id) == monitor_config.min_poll_interval

    # Increase interval for device1 only
    monitor.update_interval(home_id, device1_id, changed=False)

    # Device1 interval increased, device2 unchanged
    assert monitor.get_current_interval(home_id, device1_id) > monitor_config.min_poll_interval
    assert monitor.get_current_interval(home_id, device2_id) == monitor_config.min_poll_interval


def test_monitor_handles_pagination_in_history(
    monitor_config, mock_api_client, mock_database, sample_device
):
    """Monitor fetches all pages when history is paginated."""
    home_id = "home-456"

    # First page has next
    page1 = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 22.5},
            )
        ],
        page_info=PageInfo(
            has_next_page=True, has_previous_page=False, start_cursor=None, end_cursor="cursor-1"
        ),
    )

    # Second page is last
    page2 = HistoryResponse(
        data=[
            HistoricalDataPoint(
                timestamp=datetime.now(UTC),
                values={"temperature": 23.0},
            )
        ],
        page_info=PageInfo(
            has_next_page=False, has_previous_page=False, start_cursor=None, end_cursor=None
        ),
    )

    mock_api_client.get_device_history.side_effect = [page1, page2]

    monitor = DeviceMonitor(mock_api_client, mock_database, monitor_config)
    monitor.poll_device(home_id, sample_device)

    # Should have made two API calls
    assert mock_api_client.get_device_history.call_count == 2

    # Second call should use cursor
    second_call_kwargs = mock_api_client.get_device_history.call_args_list[1][1]
    assert second_call_kwargs["cursor"] == "cursor-1"

    # Should save combined data
    saved_measurements = mock_database.save_measurements.call_args[1]["measurements"]
    assert len(saved_measurements) == 2
