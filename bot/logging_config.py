"""
Logging configuration for the trading bot.

Sets up a ``RotatingFileHandler`` (5 MB × 5 backups) writing to
``logs/trading_bot.log`` and a console handler at WARNING+ so the terminal
stays clean — rich-formatted order summaries are separate, explicit output.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ─── Defaults ───────────────────────────────────────────────────────────────────

LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "trading_bot.log"
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 5 * 1024 * 1024   # 5 MB
BACKUP_COUNT = 5


def setup_logging(level: str = "DEBUG") -> None:
    """Configure the root logger with file and console handlers.

    Args:
        level: The logging level name (e.g. ``"DEBUG"``, ``"INFO"``).
               Applied to the root logger and the file handler.
               The console handler is always set to ``WARNING`` to keep
               terminal output clean.

    This function is idempotent — calling it more than once replaces
    existing handlers rather than duplicating them.
    """
    # Ensure log directory exists
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    numeric_level = getattr(logging, level.upper(), logging.DEBUG)

    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Remove any pre-existing handlers to avoid duplicates on re-init
    root_logger.handlers.clear()

    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

    # ── File handler (detailed, rotating) ───────────────────────────────
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(numeric_level)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    # ── Console handler (warnings and above only) ───────────────────────
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Quieten noisy third-party loggers
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
