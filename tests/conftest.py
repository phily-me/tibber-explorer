"""Shared test fixtures and utilities."""

import pytest

from tibber_explorer.models import Device, DeviceInfo, SupportedHistory


def create_test_device(
    device_id: str = "device-123",
    name: str = "Test Device",
    brand: str = "TestBrand",
    model: str = "Model-1",
    external_id: str | None = None,
    resolutions: list[str] | None = None,
) -> Device:
    """Create a test Device with the new API structure.

    Args:
        device_id: Device ID
        name: Device name
        brand: Device brand
        model: Device model
        external_id: Optional external ID
        resolutions: Supported history resolutions (defaults to ["HOURLY"])

    Returns:
        Device instance
    """
    if resolutions is None:
        resolutions = ["HOURLY"]

    return Device(
        id=device_id,
        external_id=external_id,
        info=DeviceInfo(
            name=name,
            brand=brand,
            model=model,
        ),
        supported_history=SupportedHistory(resolutions=resolutions),
    )


@pytest.fixture
def sample_device():
    """Create a sample device for testing."""
    return create_test_device()
