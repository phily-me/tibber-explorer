"""OAuth2 authentication with PKCE support for Tibber API."""

import base64
import hashlib
import json
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from tibber_explorer.config import TibberConfig


def generate_pkce_pair() -> tuple[str, str]:
    """Generate PKCE code verifier and challenge.

    Returns:
        Tuple of (code_verifier, code_challenge)
    """
    code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("utf-8")
    code_verifier = code_verifier.rstrip("=")

    challenge_bytes = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    code_challenge = base64.urlsafe_b64encode(challenge_bytes).decode("utf-8")
    code_challenge = code_challenge.rstrip("=")

    return code_verifier, code_challenge


class TokenManager:
    """Manages OAuth token persistence and validation."""

    def __init__(self, token_file: Path):
        """Initialize token manager.

        Args:
            token_file: Path to store token data
        """
        self.token_file = token_file

    def save_token(self, token_data: dict[str, Any]) -> None:
        """Save token data to file.

        Args:
            token_data: Token information to persist
        """
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_file.write_text(json.dumps(token_data, indent=2))

    def load_token(self) -> dict[str, Any] | None:
        """Load token data from file.

        Returns:
            Token data if file exists, None otherwise
        """
        if not self.token_file.exists():
            return None

        return json.loads(self.token_file.read_text())

    def is_token_expired(self, token_data: dict[str, Any]) -> bool:
        """Check if token is expired.

        Args:
            token_data: Token information containing expires_at timestamp

        Returns:
            True if token is expired, False otherwise
        """
        expires_at = token_data.get("expires_at", 0)
        return time.time() >= expires_at


class OAuthClient:
    """OAuth2 client with PKCE support for Tibber API."""

    def __init__(self, config: TibberConfig, token_manager: TokenManager):
        """Initialize OAuth client.

        Args:
            config: Tibber API configuration
            token_manager: Token persistence manager
        """
        self.config = config
        self.token_manager = token_manager
        self._code_verifier: str | None = None
        self._state: str | None = None

    def get_authorization_url(self) -> tuple[str, str]:
        """Generate OAuth authorization URL with PKCE.

        Returns:
            Tuple of (authorization_url, state)
        """
        self._code_verifier, code_challenge = generate_pkce_pair()
        self._state = secrets.token_urlsafe(32)

        params = {
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "response_type": "code",
            "scope": self.config.oauth_scopes,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": self._state,
        }

        url = f"{self.config.oauth_base_url}/connect/authorize?{urlencode(params)}"
        return url, self._state

    def exchange_code_for_token(self, code: str, state: str) -> dict[str, Any]:
        """Exchange authorization code for access token.

        Args:
            code: Authorization code from OAuth callback
            state: State parameter to validate

        Returns:
            Token data including access_token, refresh_token, expires_at
        """
        if state != self._state:
            raise ValueError("State mismatch")

        if not self._code_verifier:
            raise ValueError("No code verifier available")

        token_url = f"{self.config.oauth_base_url}/connect/token"
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri,
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
            "code_verifier": self._code_verifier,
        }

        response = requests.post(token_url, data=data)
        response.raise_for_status()

        token_response = response.json()
        token_data = {
            "access_token": token_response["access_token"],
            "refresh_token": token_response["refresh_token"],
            "expires_at": time.time() + token_response["expires_in"],
        }

        self.token_manager.save_token(token_data)
        return token_data

    def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        """Refresh an expired access token.

        Args:
            refresh_token: Refresh token to use

        Returns:
            New token data including access_token, refresh_token, expires_at
        """
        token_url = f"{self.config.oauth_base_url}/connect/token"
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
        }

        response = requests.post(token_url, data=data)
        response.raise_for_status()

        token_response = response.json()
        token_data = {
            "access_token": token_response["access_token"],
            "refresh_token": token_response["refresh_token"],
            "expires_at": time.time() + token_response["expires_in"],
        }

        self.token_manager.save_token(token_data)
        return token_data

    def get_valid_token(self) -> str:
        """Get a valid access token, refreshing if necessary.

        Returns:
            Valid access token string

        Raises:
            ValueError: If no token is available or refresh fails
        """
        token_data = self.token_manager.load_token()
        if not token_data:
            raise ValueError("No token available. Please authenticate first.")

        # Refresh token if expired
        if self.token_manager.is_token_expired(token_data):
            refresh_token = token_data.get("refresh_token")
            if not refresh_token:
                raise ValueError("No refresh token available")
            token_data = self.refresh_access_token(refresh_token)

        return token_data["access_token"]
