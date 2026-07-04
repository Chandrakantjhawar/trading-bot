"""
Low-level utility functions for the trading bot.

Handles HMAC-SHA256 request signing, timestamp generation, and parameter
redaction for safe logging.  These are pure helpers with no side effects
beyond what their names imply.
"""

import hashlib
import hmac
import time
from typing import Any
from urllib.parse import urlencode


def generate_signature(query_string: str, secret: str) -> str:
    """Compute the HMAC-SHA256 signature required by Binance's signed endpoints.

    Args:
        query_string: The URL-encoded parameter string to sign.
        secret: The API secret key.

    Returns:
        Hex-encoded signature string.
    """
    return hmac.new(
        secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def get_timestamp() -> int:
    """Return the current UTC time as milliseconds since epoch.

    Binance requires a ``timestamp`` parameter on all signed requests,
    expressed in milliseconds.
    """
    return int(time.time() * 1000)


def redact_params(params: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *params* with sensitive values masked.

    Redacts ``signature`` and any key containing ``key`` (case-insensitive)
    so that log entries never leak secrets.

    Args:
        params: The original request parameters.

    Returns:
        A **new** dict safe for logging.
    """
    redacted = {}
    for k, v in params.items():
        lower = k.lower()
        if lower == "signature" or "key" in lower:
            redacted[k] = "***REDACTED***"
        else:
            redacted[k] = v
    return redacted


def build_query_string(params: dict[str, Any]) -> str:
    """Build a URL-encoded query string from a dict, filtering out ``None`` values.

    Values are converted to strings (important for ``Decimal`` values to
    avoid scientific-notation surprises).

    Args:
        params: The parameter dict (may contain ``None`` values).

    Returns:
        URL-encoded query string.
    """
    filtered = {k: str(v) for k, v in params.items() if v is not None}
    return urlencode(filtered)
