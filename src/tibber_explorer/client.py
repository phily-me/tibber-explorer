"""API client for Tibber Data API."""

from typing import Any

import requests

from tibber_explorer.auth import OAuthClient
from tibber_explorer.models import Device, HistoryResponse, Home


class TibberAPIClient:
    """REST API client for Tibber Data API with automatic token refresh."""

    def __init__(self, oauth_client: OAuthClient):
        """Initialize API client.

        Args:
            oauth_client: OAuth client for authentication
        """
        self.oauth_client = oauth_client
        self.base_url = "https://data-api.tibber.com/v1"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "tibber-explorer/1.0",
            }
        )

    def _make_request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        retry_on_401: bool = True,
    ) -> dict[str, Any] | list[dict[str, Any]]:
        """Make HTTP request with automatic token refresh.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            params: Query parameters
            retry_on_401: Whether to retry on 401 with token refresh

        Returns:
            JSON response data

        Raises:
            Exception: On non-successful HTTP response
        """
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        token = self.oauth_client.get_valid_token()

        headers = {"Authorization": f"Bearer {token}"}
        response = self.session.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
        )

        # Retry once on 401 with fresh token
        if response.status_code == 401 and retry_on_401:
            # Force token refresh by getting a new one
            token = self.oauth_client.get_valid_token()
            headers = {"Authorization": f"Bearer {token}"}
            response = self.session.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
            )

        if response.status_code != 200:
            raise Exception(
                f"API request failed with status {response.status_code}: {response.text}"
            )

        return response.json()

    def get_homes(self) -> list[Home]:
        """Fetch list of all homes.

        Returns:
            List of Home objects
        """
        data = self._make_request("GET", "/homes")
        if isinstance(data, dict) and "homes" in data:
            return [Home(**home) for home in data["homes"]]
        if isinstance(data, list):
            return [Home(**home) for home in data]
        return []

    def get_devices(self, home_id: str) -> list[Device]:
        """Fetch devices for a specific home.

        Args:
            home_id: ID of the home

        Returns:
            List of Device objects
        """
        data = self._make_request("GET", f"/homes/{home_id}/devices")
        if isinstance(data, dict) and "devices" in data:
            return [Device(**device) for device in data["devices"]]
        if isinstance(data, list):
            return [Device(**device) for device in data]
        return []

    def get_device(self, home_id: str, device_id: str) -> Device:
        """Fetch detailed information for a specific device.

        Args:
            home_id: ID of the home
            device_id: ID of the device

        Returns:
            Device object
        """
        data = self._make_request("GET", f"/homes/{home_id}/devices/{device_id}")
        if isinstance(data, dict):
            return Device(**data)
        raise ValueError(f"Unexpected response format: {data}")

    def get_device_history(
        self,
        home_id: str,
        device_id: str,
        cursor: str | None = None,
        resolution: str = "HOURLY",
        since: str | None = None,
    ) -> HistoryResponse:
        """Fetch historical data for a device with pagination.

        Args:
            home_id: ID of the home
            device_id: ID of the device
            cursor: Optional cursor for pagination
            resolution: Time resolution (HOURLY, DAILY, etc.)
            since: ISO timestamp for start of data range

        Returns:
            HistoryResponse with data and pagination info
        """
        params = {}
        if cursor:
            params["cursor"] = cursor
        else:
            # When no cursor, we need resolution and either since or until
            params["resolution"] = resolution
            if since:
                params["since"] = since

        data = self._make_request(
            "GET",
            f"/homes/{home_id}/devices/{device_id}/history",
            params=params,
        )

        if isinstance(data, dict):
            return HistoryResponse(**data)
        raise ValueError(f"Unexpected response format: {data}")
