"""
Application configuration loaded from environment variables.

Uses ``pydantic-settings`` to parse and validate environment variables
(optionally loaded from a ``.env`` file via ``python-dotenv``).  Secrets
are **never** exposed in logs, CLI output, or exception messages.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict

from bot.constants import DEFAULT_BASE_URL, DEFAULT_LOG_LEVEL, DEFAULT_RECV_WINDOW, DEFAULT_TIMEOUT
from bot.exceptions import ConfigurationError


class Settings(BaseSettings):
    """Typed, validated application settings.

    All values are read from environment variables (or a ``.env`` file in the
    working directory).  ``BINANCE_API_KEY`` and ``BINANCE_SECRET_KEY`` are
    required — everything else has sensible defaults.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Required ────────────────────────────────────────────────────────────
    binance_api_key: str = ""
    binance_secret_key: str = ""

    # ── Optional (with defaults) ────────────────────────────────────────────
    binance_base_url: str = DEFAULT_BASE_URL
    request_timeout: int = DEFAULT_TIMEOUT
    recv_window: int = DEFAULT_RECV_WINDOW
    log_level: str = DEFAULT_LOG_LEVEL

    def validate_required(self) -> None:
        """Raise ``ConfigurationError`` if any required field is empty."""
        if not self.binance_api_key:
            raise ConfigurationError(
                "BINANCE_API_KEY is not set. "
                "Copy .env.example to .env and fill in your testnet credentials."
            )
        if not self.binance_secret_key:
            raise ConfigurationError(
                "BINANCE_SECRET_KEY is not set. "
                "Copy .env.example to .env and fill in your testnet credentials."
            )


def load_settings() -> Settings:
    """Load, validate, and return the application settings.

    Returns:
        A fully validated ``Settings`` instance.

    Raises:
        ConfigurationError: If required environment variables are missing.
    """
    settings = Settings()
    settings.validate_required()
    return settings
