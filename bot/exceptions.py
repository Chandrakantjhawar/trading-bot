"""
Custom exception hierarchy for the trading bot.

Every exception inherits from ``TradingBotError`` so callers can catch the
full family with a single ``except`` clause when needed.  Each subclass
carries structured context (e.g. Binance error code) so the CLI layer can
render actionable messages without parsing free-text strings.
"""


class TradingBotError(Exception):
    """Base exception for all trading-bot errors."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class ValidationError(TradingBotError):
    """Raised when user input or order parameters fail validation.

    Examples: unknown symbol, quantity violating LOT_SIZE, missing price
    for a LIMIT order.
    """


class APIError(TradingBotError):
    """Raised when Binance returns a recognised error response.

    Attributes:
        code: Binance's numeric error code (e.g. -1121 for invalid symbol).
        msg:  Binance's human-readable error message.
        http_status: The HTTP status code of the response.
    """

    def __init__(self, code: int, msg: str, http_status: int = 400) -> None:
        self.code = code
        self.msg = msg
        self.http_status = http_status
        super().__init__(f"Binance API error {code}: {msg}")


class AuthenticationError(TradingBotError):
    """Raised when API credentials are missing, invalid, or expired.

    Typical Binance codes: -2014 (bad API key), -2015 (invalid/expired key).
    """

    def __init__(self, message: str = "Authentication failed — check your API key and secret.") -> None:
        super().__init__(message)


class NetworkError(TradingBotError):
    """Raised when the Binance API is unreachable after all retry attempts.

    Wraps connection errors, DNS failures, and timeouts.
    """

    def __init__(self, message: str = "Could not reach Binance Testnet — check your network connection.") -> None:
        super().__init__(message)


class ConfigurationError(TradingBotError):
    """Raised when required configuration is missing or invalid.

    Examples: empty API key, malformed base URL.
    """
