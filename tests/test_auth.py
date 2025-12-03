"""Tests for OAuth2 authentication with PKCE."""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from tibber_explorer.auth import (
    OAuthClient,
    TokenManager,
    generate_pkce_pair,
)
from tibber_explorer.config import TibberConfig


class TestPKCE:
    """Test PKCE code verifier and challenge generation."""

    def test_generate_pkce_pair_returns_verifier_and_challenge(self):
        """PKCE pair should contain code verifier and challenge."""
        verifier, challenge = generate_pkce_pair()

        assert isinstance(verifier, str)
        assert isinstance(challenge, str)
        assert len(verifier) >= 43
        assert len(verifier) <= 128
        assert len(challenge) > 0

    def test_generate_pkce_pair_is_unique(self):
        """Each PKCE pair should be unique."""
        verifier1, challenge1 = generate_pkce_pair()
        verifier2, challenge2 = generate_pkce_pair()

        assert verifier1 != verifier2
        assert challenge1 != challenge2


class TestTokenManager:
    """Test token persistence and validation."""

    def test_save_and_load_token(self, tmp_path):
        """Should save and load OAuth tokens."""
        token_file = tmp_path / "token.json"
        manager = TokenManager(token_file)

        token_data = {
            "access_token": "test_access_token",
            "refresh_token": "test_refresh_token",
            "expires_at": 1234567890,
        }

        manager.save_token(token_data)
        loaded = manager.load_token()

        assert loaded == token_data

    def test_load_token_returns_none_when_file_missing(self, tmp_path):
        """Should return None when token file doesn't exist."""
        token_file = tmp_path / "nonexistent.json"
        manager = TokenManager(token_file)

        assert manager.load_token() is None

    def test_is_token_expired_with_expired_token(self):
        """Should detect expired tokens."""
        manager = TokenManager(Path("/tmp/test"))

        token_data = {"expires_at": 1000000000}

        assert manager.is_token_expired(token_data) is True

    def test_is_token_expired_with_valid_token(self):
        """Should detect valid non-expired tokens."""
        manager = TokenManager(Path("/tmp/test"))

        future_timestamp = 9999999999
        token_data = {"expires_at": future_timestamp}

        assert manager.is_token_expired(token_data) is False


class TestOAuthClient:
    """Test OAuth2 authentication flow."""

    @pytest.fixture
    def config(self, monkeypatch):
        """Create test configuration."""
        monkeypatch.setenv("TIBBER_CLIENT_ID", "test_client_id")
        monkeypatch.setenv("TIBBER_CLIENT_SECRET", "test_client_secret")
        monkeypatch.setenv("TIBBER_REDIRECT_URI", "http://localhost:8080/callback")
        return TibberConfig()

    @pytest.fixture
    def token_manager(self, tmp_path):
        """Create test token manager."""
        return TokenManager(tmp_path / "token.json")

    def test_get_authorization_url(self, config, token_manager):
        """Should generate authorization URL with PKCE challenge."""
        client = OAuthClient(config, token_manager)

        url, state = client.get_authorization_url()

        assert url.startswith(f"{config.oauth_base_url}/connect/authorize")
        assert "client_id=test_client_id" in url
        assert "redirect_uri=" in url
        assert "scope=" in url
        assert "code_challenge=" in url
        assert "code_challenge_method=S256" in url
        assert "state=" in url
        assert isinstance(state, str)
        assert len(state) > 0

    def test_exchange_code_for_token_success(self, config, token_manager):
        """Should exchange authorization code for access token."""
        client = OAuthClient(config, token_manager)

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "access_token": "new_access_token",
            "refresh_token": "new_refresh_token",
            "expires_in": 3600,
        }

        with patch("requests.post", return_value=mock_response):
            url, state = client.get_authorization_url()
            token = client.exchange_code_for_token("auth_code", state)

        assert token["access_token"] == "new_access_token"
        assert token["refresh_token"] == "new_refresh_token"
        assert "expires_at" in token

    def test_refresh_access_token(self, config, token_manager):
        """Should refresh expired access token using refresh token."""
        client = OAuthClient(config, token_manager)

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "access_token": "refreshed_access_token",
            "refresh_token": "new_refresh_token",
            "expires_in": 3600,
        }

        with patch("requests.post", return_value=mock_response):
            token = client.refresh_access_token("old_refresh_token")

        assert token["access_token"] == "refreshed_access_token"
        assert token["refresh_token"] == "new_refresh_token"
        assert "expires_at" in token
