"""
Tests for ``bot.client.BinanceFuturesClient``.

All HTTP interactions are mocked with the ``responses`` library — no real
network calls are made.
"""

import hashlib
import hmac
import pytest
import requests
import responses
from decimal import Decimal

from bot.client import BinanceFuturesClient
from bot.config import Settings
from bot.constants import DEFAULT_BASE_URL, ENDPOINT_EXCHANGE_INFO, ENDPOINT_ORDER, ENDPOINT_SERVER_TIME
from bot.exceptions import APIError, AuthenticationError, NetworkError
from bot.utils import generate_signature


# ─── Fixtures ────────────────────────────────────────────────────────────────────

@pytest.fixture
def settings() -> Settings:
    """Test settings with dummy credentials."""
    return Settings(
        binance_api_key="test_api_key",
        binance_secret_key="test_secret_key",
        binance_base_url=DEFAULT_BASE_URL,
        request_timeout=5,
        recv_window=5000,
        log_level="DEBUG",
    )


@pytest.fixture
def client(settings: Settings) -> BinanceFuturesClient:
    """A client instance backed by test settings."""
    return BinanceFuturesClient(settings)


EXCHANGE_INFO_RESPONSE = {
    "symbols": [
        {
            "symbol": "BTCUSDT",
            "filters": [
                {"filterType": "LOT_SIZE", "minQty": "0.001", "maxQty": "1000", "stepSize": "0.001"},
                {"filterType": "PRICE_FILTER", "minPrice": "0.01", "maxPrice": "1000000", "tickSize": "0.10"},
                {"filterType": "MIN_NOTIONAL", "notional": "5"},
            ],
        }
    ]
}


# ─── Signing ─────────────────────────────────────────────────────────────────────

class TestSignature:
    """Verify HMAC-SHA256 signing against a known vector."""

    def test_known_vector(self) -> None:
        secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
        query = "symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&timestamp=1499827319559"
        expected = hmac.new(
            secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        result = generate_signature(query, secret)
        assert result == expected


# ─── get_exchange_info ───────────────────────────────────────────────────────────

class TestGetExchangeInfo:
    """Tests for the exchange info endpoint."""

    @responses.activate
    def test_success(self, client: BinanceFuturesClient) -> None:
        responses.add(
            responses.GET,
            f"{DEFAULT_BASE_URL}{ENDPOINT_EXCHANGE_INFO}",
            json=EXCHANGE_INFO_RESPONSE,
            status=200,
        )
        data = client.get_exchange_info()
        assert "symbols" in data
        assert data["symbols"][0]["symbol"] == "BTCUSDT"

    @responses.activate
    def test_caching(self, client: BinanceFuturesClient) -> None:
        """Second call should hit the cache, not the network."""
        responses.add(
            responses.GET,
            f"{DEFAULT_BASE_URL}{ENDPOINT_EXCHANGE_INFO}",
            json=EXCHANGE_INFO_RESPONSE,
            status=200,
        )
        client.get_exchange_info()
        client.get_exchange_info()
        assert len(responses.calls) == 1


# ─── get_symbol_filters ─────────────────────────────────────────────────────────

class TestGetSymbolFilters:
    """Tests for symbol filter resolution."""

    @responses.activate
    def test_known_symbol(self, client: BinanceFuturesClient) -> None:
        responses.add(
            responses.GET,
            f"{DEFAULT_BASE_URL}{ENDPOINT_EXCHANGE_INFO}",
            json=EXCHANGE_INFO_RESPONSE,
            status=200,
        )
        filters = client.get_symbol_filters("BTCUSDT")
        assert filters.symbol == "BTCUSDT"
        assert filters.lot_size.step_size == Decimal("0.001")

    @responses.activate
    def test_unknown_symbol(self, client: BinanceFuturesClient) -> None:
        responses.add(
            responses.GET,
            f"{DEFAULT_BASE_URL}{ENDPOINT_EXCHANGE_INFO}",
            json=EXCHANGE_INFO_RESPONSE,
            status=200,
        )
        with pytest.raises(APIError, match="Unknown symbol"):
            client.get_symbol_filters("FAKEUSDT")


# ─── create_order ────────────────────────────────────────────────────────────────

class TestCreateOrder:
    """Tests for the order-placement endpoint."""

    @responses.activate
    def test_success(self, client: BinanceFuturesClient) -> None:
        order_response = {
            "orderId": 123456,
            "symbol": "BTCUSDT",
            "status": "FILLED",
            "clientOrderId": "abc123",
            "origQty": "0.001",
            "executedQty": "0.001",
            "avgPrice": "60000.00",
            "type": "MARKET",
            "side": "BUY",
        }
        responses.add(
            responses.POST,
            f"{DEFAULT_BASE_URL}{ENDPOINT_ORDER}",
            json=order_response,
            status=200,
        )
        result = client.create_order(
            symbol="BTCUSDT",
            side="BUY",
            type="MARKET",
            quantity="0.001",
        )
        assert result["orderId"] == 123456
        assert result["status"] == "FILLED"

    @responses.activate
    def test_api_error(self, client: BinanceFuturesClient) -> None:
        responses.add(
            responses.POST,
            f"{DEFAULT_BASE_URL}{ENDPOINT_ORDER}",
            json={"code": -1121, "msg": "Invalid symbol."},
            status=400,
        )
        with pytest.raises(APIError) as exc_info:
            client.create_order(symbol="FAKEUSDT", side="BUY", type="MARKET", quantity="1")
        assert exc_info.value.code == -1121

    @responses.activate
    def test_auth_error(self, client: BinanceFuturesClient) -> None:
        responses.add(
            responses.POST,
            f"{DEFAULT_BASE_URL}{ENDPOINT_ORDER}",
            json={"code": -2015, "msg": "Invalid API-key, IP, or permissions."},
            status=400,
        )
        with pytest.raises(AuthenticationError):
            client.create_order(symbol="BTCUSDT", side="BUY", type="MARKET", quantity="0.001")


# ─── Network errors ─────────────────────────────────────────────────────────────

class TestNetworkErrors:
    """Tests for network failure handling."""

    @responses.activate
    def test_connection_error_on_get(self, client: BinanceFuturesClient) -> None:
        """GET endpoints should raise NetworkError after retries."""
        responses.add(
            responses.GET,
            f"{DEFAULT_BASE_URL}{ENDPOINT_SERVER_TIME}",
            body=requests.exceptions.ConnectionError("DNS resolution failed"),
        )
        with pytest.raises(NetworkError):
            client.get_server_time()
