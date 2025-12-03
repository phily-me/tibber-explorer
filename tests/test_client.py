"""Test API client for Tibber Data API."""

from unittest.mock import Mock

import pytest
import requests_mock

from tibber_explorer.auth import OAuthClient
from tibber_explorer.client import TibberAPIClient
from tibber_explorer.models import Device, HistoryResponse, Home


class TestTibberAPIClient:
    """Tests for TibberAPIClient."""

    @pytest.fixture
    def mock_oauth_client(self):
        """Mock OAuth client for testing."""
        oauth = Mock(spec=OAuthClient)
        oauth.get_valid_token.return_value = "valid-access-token"
        return oauth

    @pytest.fixture
    def client(self, mock_oauth_client):
        """Create TibberAPIClient with mocked OAuth."""
        return TibberAPIClient(oauth_client=mock_oauth_client)

    def test_client_initialization_with_oauth(self, mock_oauth_client):
        """Client initializes with OAuth client."""
        client = TibberAPIClient(oauth_client=mock_oauth_client)
        assert client.base_url == "https://data-api.tibber.com/v1"
        assert client.oauth_client == mock_oauth_client

    def test_get_homes_success(self, client, mock_oauth_client):
        """Client fetches list of homes successfully."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes",
                json=[
                    {"id": "home-1", "name": "Home 1"},
                    {"id": "home-2", "name": "Home 2"},
                ],
            )

            homes = client.get_homes()

            assert len(homes) == 2
            assert isinstance(homes[0], Home)
            assert homes[0].id == "home-1"
            assert homes[1].name == "Home 2"

            # Verify authorization header was set
            assert m.last_request.headers["Authorization"] == "Bearer valid-access-token"

    def test_get_devices_for_home_success(self, client):
        """Client fetches devices for a specific home."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes/home-123/devices",
                json={
                    "devices": [
                        {
                            "id": "device-1",
                            "externalId": "ext-1",
                            "info": {
                                "name": "Smart Plug",
                                "brand": "Tibber",
                                "model": "TP-001",
                            },
                            "supportedHistory": {"resolutions": []},
                        }
                    ]
                },
            )

            devices = client.get_devices("home-123")

            assert len(devices) == 1
            assert isinstance(devices[0], Device)
            assert devices[0].id == "device-1"
            assert devices[0].name == "Smart Plug"
            assert devices[0].brand == "Tibber"

    def test_get_device_detail_success(self, client):
        """Client fetches detailed information for a specific device."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes/home-123/devices/device-456",
                json={
                    "id": "device-456",
                    "externalId": "ext-456",
                    "info": {
                        "name": "Energy Meter",
                        "brand": "Tibber",
                        "model": "EM-001",
                    },
                    "supportedHistory": {"resolutions": []},
                },
            )

            device = client.get_device("home-123", "device-456")

            assert isinstance(device, Device)
            assert device.id == "device-456"
            assert device.name == "Energy Meter"
            assert device.brand == "Tibber"
            assert device.model == "EM-001"

    def test_get_device_history_success(self, client):
        """Client fetches historical data with pagination."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes/home-123/devices/device-456/history",
                json={
                    "data": [
                        {
                            "timestamp": "2025-12-03T10:00:00Z",
                            "values": {"power": 1200, "energy": 2.5},
                        },
                        {
                            "timestamp": "2025-12-03T11:00:00Z",
                            "values": {"power": 1300, "energy": 2.8},
                        },
                    ],
                    "page_info": {
                        "has_next_page": True,
                        "has_previous_page": False,
                        "start_cursor": "c1",
                        "end_cursor": "c2",
                    },
                },
            )

            history = client.get_device_history("home-123", "device-456")

            assert isinstance(history, HistoryResponse)
            assert len(history.data) == 2
            assert history.data[0].values["power"] == 1200
            assert history.page_info.has_next_page is True
            assert history.page_info.end_cursor == "c2"

    def test_get_device_history_with_cursor_pagination(self, client):
        """Client supports cursor-based pagination for history."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes/home-123/devices/device-456/history?cursor=next-page",
                json={
                    "data": [
                        {
                            "timestamp": "2025-12-03T12:00:00Z",
                            "values": {"power": 1400},
                        }
                    ],
                    "page_info": {
                        "has_next_page": False,
                        "has_previous_page": True,
                        "start_cursor": "c3",
                        "end_cursor": "c4",
                    },
                },
            )

            history = client.get_device_history("home-123", "device-456", cursor="next-page")

            assert len(history.data) == 1
            assert history.page_info.has_next_page is False

    def test_client_refreshes_token_on_401(self, client, mock_oauth_client):
        """Client automatically refreshes token when receiving 401."""
        # First call returns fresh token, second call returns refreshed token
        mock_oauth_client.get_valid_token.side_effect = [
            "expired-token",
            "refreshed-token",
        ]

        with requests_mock.Mocker() as m:
            # First request fails with 401, second succeeds
            m.get(
                "https://data-api.tibber.com/v1/homes",
                [
                    {"status_code": 401, "json": {"error": "Unauthorized"}},
                    {"status_code": 200, "json": [{"id": "home-1", "name": "Home"}]},
                ],
            )

            homes = client.get_homes()

            assert len(homes) == 1
            # Verify token was refreshed
            assert mock_oauth_client.get_valid_token.call_count == 2

    def test_client_raises_on_non_200_response(self, client):
        """Client raises exception on non-successful HTTP response."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes",
                status_code=500,
                json={"error": "Internal Server Error"},
            )

            with pytest.raises(Exception) as exc_info:
                client.get_homes()

            assert "500" in str(exc_info.value) or "error" in str(exc_info.value).lower()

    def test_client_includes_user_agent_header(self, client):
        """Client includes User-Agent header in requests."""
        with requests_mock.Mocker() as m:
            m.get(
                "https://data-api.tibber.com/v1/homes",
                json=[],
            )

            client.get_homes()

            assert "User-Agent" in m.last_request.headers
            assert "tibber-explorer" in m.last_request.headers["User-Agent"]
