"""Configuration management using environment variables and platformdirs."""

from pathlib import Path

import platformdirs
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class TibberConfig(BaseSettings):
    """Tibber API configuration loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
    )

    client_id: str = Field(..., validation_alias="TIBBER_CLIENT_ID")
    client_secret: str = Field(..., validation_alias="TIBBER_CLIENT_SECRET")
    redirect_uri: str = Field(
        default="http://localhost:8080/callback",
        validation_alias="TIBBER_REDIRECT_URI",
    )
    oauth_base_url: str = Field(
        default="https://thewall.tibber.com",
        validation_alias="TIBBER_OAUTH_BASE_URL",
    )
    api_base_url: str = Field(
        default="https://data-api.tibber.com",
        validation_alias="TIBBER_API_BASE_URL",
    )
    oauth_scopes: str = Field(
        default=("openid profile email offline_access data-api-user-read data-api-homes-read"),
        validation_alias="TIBBER_OAUTH_SCOPES",
    )


def get_data_dir() -> Path:
    """Get platform-specific data directory."""
    path = Path(platformdirs.user_data_dir("tibber-explorer", "tibber"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_cache_dir() -> Path:
    """Get platform-specific cache directory for tokens."""
    path = Path(platformdirs.user_cache_dir("tibber-explorer", "tibber"))
    path.mkdir(parents=True, exist_ok=True)
    return path
