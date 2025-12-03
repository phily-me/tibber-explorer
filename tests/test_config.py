"""Tests for configuration management."""

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError


def test_config_requires_client_id(monkeypatch):
    """Config must fail if TIBBER_CLIENT_ID is missing."""
    from tibber_explorer.config import TibberConfig

    monkeypatch.delenv("TIBBER_CLIENT_ID", raising=False)
    monkeypatch.setenv("TIBBER_CLIENT_SECRET", "test_secret")

    with pytest.raises(ValidationError) as exc_info:
        TibberConfig(_env_file=None)

    assert "tibber_client_id" in str(exc_info.value).lower()


def test_config_requires_client_secret(monkeypatch):
    """Config must fail if TIBBER_CLIENT_SECRET is missing."""
    from tibber_explorer.config import TibberConfig

    monkeypatch.setenv("TIBBER_CLIENT_ID", "test_id")
    monkeypatch.delenv("TIBBER_CLIENT_SECRET", raising=False)

    with pytest.raises(ValidationError) as exc_info:
        TibberConfig(_env_file=None)

    assert "tibber_client_secret" in str(exc_info.value).lower()


def test_config_forbids_unknown_env_vars(monkeypatch):
    """Config must fail if unknown env vars are passed as extra fields."""
    from tibber_explorer.config import TibberConfig

    monkeypatch.setenv("TIBBER_CLIENT_ID", "test_id")
    monkeypatch.setenv("TIBBER_CLIENT_SECRET", "test_secret")

    with pytest.raises(ValidationError) as exc_info:
        TibberConfig(unknown_field="should_fail")

    assert "extra" in str(exc_info.value).lower()


def test_config_loads_from_env_file(monkeypatch):
    """Config successfully loads from .env file."""
    from tibber_explorer.config import TibberConfig

    with tempfile.TemporaryDirectory() as tmpdir:
        env_file = Path(tmpdir) / ".env"
        env_file.write_text("TIBBER_CLIENT_ID=file_id\nTIBBER_CLIENT_SECRET=file_secret\n")

        monkeypatch.delenv("TIBBER_CLIENT_ID", raising=False)
        monkeypatch.delenv("TIBBER_CLIENT_SECRET", raising=False)

        config = TibberConfig(_env_file=env_file)

        assert config.client_id == "file_id"
        assert config.client_secret == "file_secret"


def test_config_has_default_redirect_uri(monkeypatch):
    """Config provides default redirect_uri for localhost."""
    from tibber_explorer.config import TibberConfig

    monkeypatch.setenv("TIBBER_CLIENT_ID", "test_id")
    monkeypatch.setenv("TIBBER_CLIENT_SECRET", "test_secret")
    monkeypatch.delenv("TIBBER_REDIRECT_URI", raising=False)

    config = TibberConfig(_env_file=None)

    assert config.redirect_uri == "http://localhost:8080/callback"


def test_get_data_dir_creates_directory():
    """get_data_dir() creates platform-specific data directory."""
    from tibber_explorer.config import get_data_dir

    data_dir = get_data_dir()

    assert data_dir.exists()
    assert data_dir.is_dir()
    assert "tibber" in str(data_dir).lower()


def test_get_cache_dir_creates_directory():
    """get_cache_dir() creates platform-specific cache directory."""
    from tibber_explorer.config import get_cache_dir

    cache_dir = get_cache_dir()

    assert cache_dir.exists()
    assert cache_dir.is_dir()
    assert "tibber" in str(cache_dir).lower()
