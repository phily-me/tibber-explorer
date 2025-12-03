"""Tests for CLI utility functions."""

from unittest.mock import Mock, patch

import click
import pytest

from tibber_explorer.cli_utils import (
    ValidationError,
    handle_cli_errors,
    validate_authentication,
    validate_device_exists,
    validate_home_exists,
)
from tibber_explorer.models import Device, DeviceInfo, Home, SupportedHistory


class TestValidationError:
    """Test the ValidationError exception."""

    def test_validation_error_can_be_raised(self):
        """Test that ValidationError can be raised."""
        with pytest.raises(ValidationError):
            raise ValidationError("Test error")

    def test_validation_error_has_message(self):
        """Test that ValidationError contains the error message."""
        error_message = "Invalid input"
        with pytest.raises(ValidationError, match=error_message):
            raise ValidationError(error_message)

    def test_validation_error_can_be_caught(self):
        """Test that ValidationError can be caught and handled."""
        try:
            raise ValidationError("Test error")
        except ValidationError as e:
            assert str(e) == "Test error"


class TestHandleCliErrors:
    """Test the handle_cli_errors decorator."""

    def test_decorator_catches_exception_and_formats_it(self):
        """Test that decorator catches exceptions and formats them."""

        @handle_cli_errors(error_msg_prefix="Failed to execute")
        def failing_function():
            raise ValueError("Something went wrong")

        with patch("tibber_explorer.cli_formatting.formatter") as mock_formatter:
            with pytest.raises(click.Abort):
                failing_function()

            # Should have called formatter.error
            mock_formatter.error.assert_called_once()

    def test_decorator_with_hint_for_exception_type(self):
        """Test that decorator provides hints based on exception type."""

        @handle_cli_errors(
            error_msg_prefix="Operation failed", hints={ValueError: "Check your input values"}
        )
        def failing_function():
            raise ValueError("Bad value")

        with patch("tibber_explorer.cli_formatting.formatter") as mock_formatter:
            with pytest.raises(click.Abort):
                failing_function()

            # Should have passed the hint
            call_args = mock_formatter.error.call_args
            assert "Check your input values" in str(call_args)

    def test_decorator_passes_through_successful_calls(self):
        """Test that decorator doesn't interfere with successful function calls."""

        @handle_cli_errors(error_msg_prefix="Failed")
        def successful_function(x, y):
            return x + y

        result = successful_function(2, 3)
        assert result == 5

    def test_decorator_handles_validation_error(self):
        """Test that decorator properly handles ValidationError."""

        @handle_cli_errors(error_msg_prefix="Validation failed")
        def validate_something():
            raise ValidationError("Invalid data")

        with patch("tibber_explorer.cli_formatting.formatter") as mock_formatter:
            with pytest.raises(click.Abort):
                validate_something()

            mock_formatter.error.assert_called_once()


class TestValidateAuthentication:
    """Test the validate_authentication function."""

    def test_validate_authentication_raises_when_no_token(self):
        """Test that validate_authentication raises when token doesn't exist."""
        mock_token_manager = Mock()
        mock_token_manager.load_token.return_value = None

        with pytest.raises(ValidationError, match="[Nn]ot authenticated"):
            validate_authentication(mock_token_manager)

    def test_validate_authentication_raises_when_token_expired(self):
        """Test that validate_authentication raises when token is expired."""
        mock_token_manager = Mock()
        mock_token_manager.load_token.return_value = {"access_token": "test"}
        mock_token_manager.is_token_expired.return_value = True

        with pytest.raises(ValidationError, match="[Ee]xpired|[Ii]nvalid"):
            validate_authentication(mock_token_manager)

    def test_validate_authentication_passes_with_valid_token(self):
        """Test that validate_authentication passes with valid token."""
        mock_token_manager = Mock()
        mock_token_manager.load_token.return_value = {"access_token": "test"}
        mock_token_manager.is_token_expired.return_value = False

        # Should not raise
        validate_authentication(mock_token_manager)


class TestValidateHomeExists:
    """Test the validate_home_exists function."""

    def test_validate_home_exists_returns_home_when_found(self):
        """Test that validate_home_exists returns Home object when found."""
        mock_api = Mock()
        test_home = Home(id="home-123", name="Test Home")
        mock_api.get_homes.return_value = [test_home]

        result = validate_home_exists(mock_api, "home-123")

        assert result == test_home

    def test_validate_home_exists_raises_when_not_found(self):
        """Test that validate_home_exists raises ValidationError when home not found."""
        mock_api = Mock()
        mock_api.get_homes.return_value = [Home(id="home-456", name="Other Home")]

        with pytest.raises(ValidationError, match="[Hh]ome.*not found"):
            validate_home_exists(mock_api, "home-123")

    def test_validate_home_exists_raises_when_no_homes(self):
        """Test that validate_home_exists raises when no homes available."""
        mock_api = Mock()
        mock_api.get_homes.return_value = []

        with pytest.raises(ValidationError):
            validate_home_exists(mock_api, "home-123")


class TestValidateDeviceExists:
    """Test the validate_device_exists function."""

    def test_validate_device_exists_returns_device_when_found(self):
        """Test that validate_device_exists returns Device when found."""
        mock_api = Mock()
        test_device = Device(
            id="device-123",
            info=DeviceInfo(name="Test Device", brand="TestBrand", model="Model-1"),
            supported_history=SupportedHistory(resolutions=["HOURLY"]),
        )
        mock_api.get_device.return_value = test_device

        result = validate_device_exists(mock_api, "home-123", "device-123")

        assert result == test_device
        mock_api.get_device.assert_called_once_with("home-123", "device-123")

    def test_validate_device_exists_raises_when_not_found(self):
        """Test that validate_device_exists raises ValidationError when device not found."""
        mock_api = Mock()
        mock_api.get_device.return_value = None

        with pytest.raises(ValidationError, match="[Dd]evice.*not found"):
            validate_device_exists(mock_api, "home-123", "device-123")

    def test_validate_device_exists_raises_on_api_error(self):
        """Test that validate_device_exists raises ValidationError on API errors."""
        mock_api = Mock()
        mock_api.get_device.side_effect = Exception("API Error")

        with pytest.raises(ValidationError):
            validate_device_exists(mock_api, "home-123", "device-123")
