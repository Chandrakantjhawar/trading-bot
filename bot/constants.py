"""
Constants and enumerations for the trading bot.

Centralises all enum types (OrderSide, OrderType, TimeInForce) and API
endpoint paths so they are never scattered as magic strings across modules.
"""

from enum import Enum


# ─── Order Enums ────────────────────────────────────────────────────────────────

class OrderSide(str, Enum):
    """Valid order sides for Binance Futures."""
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    """Supported order types."""
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"


class TimeInForce(str, Enum):
    """Time-in-force policies for limit-style orders."""
    GTC = "GTC"  # Good Till Cancel
    IOC = "IOC"  # Immediate Or Cancel
    FOK = "FOK"  # Fill Or Kill


# ─── API Endpoints ──────────────────────────────────────────────────────────────

ENDPOINT_ORDER = "/fapi/v1/order"
ENDPOINT_EXCHANGE_INFO = "/fapi/v1/exchangeInfo"
ENDPOINT_SERVER_TIME = "/fapi/v1/time"

# ─── Recognised Testnet / Demo Hosts ────────────────────────────────────────────
# Used by the CLI safety guard — if the configured base URL is NOT in this set,
# the user must explicitly acknowledge they are trading on a non-testnet endpoint.

RECOGNISED_TESTNET_HOSTS = frozenset({
    "testnet.binancefuture.com",
    "demo-fapi.binance.com",
})

# ─── Defaults ───────────────────────────────────────────────────────────────────

DEFAULT_BASE_URL = "https://testnet.binancefuture.com"
DEFAULT_TIMEOUT = 10          # seconds
DEFAULT_RECV_WINDOW = 5000    # milliseconds
DEFAULT_LOG_LEVEL = "DEBUG"
