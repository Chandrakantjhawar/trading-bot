"""
Tests for ``bot.orders.OrderService``.

Uses mocked ``BinanceFuturesClient`` to test order placement logic
without network calls.
"""

import pytest
from decimal import Decimal
from unittest.mock import MagicMock

from bot.constants import OrderSide, OrderType, TimeInForce
from bot.exceptions import ValidationError, APIError
from bot.models import (
    LotSizeFilter,
    MinNotionalFilter,
    OrderRequest,
    PriceFilter,
    SymbolFilters,
)
from bot.orders import OrderService


# ─── Fixtures ────────────────────────────────────────────────────────────────────

@pytest.fixture
def btcusdt_filters() -> SymbolFilters:
    return SymbolFilters(
        symbol="BTCUSDT",
        lot_size=LotSizeFilter(minQty="0.001", maxQty="1000", stepSize="0.001"),
        price_filter=PriceFilter(minPrice="0.01", maxPrice="1000000", tickSize="0.10"),
        min_notional=MinNotionalFilter(notional=Decimal("5")),
    )


@pytest.fixture
def mock_client(btcusdt_filters: SymbolFilters) -> MagicMock:
    client = MagicMock()
    client.get_symbol_filters.return_value = btcusdt_filters
    return client


@pytest.fixture
def service(mock_client: MagicMock) -> OrderService:
    return OrderService(mock_client)


# ─── Successful Orders ──────────────────────────────────────────────────────────

class TestPlaceOrder:
    """Tests for successful order placement."""

    def test_market_order(self, service: OrderService, mock_client: MagicMock) -> None:
        mock_client.create_order.return_value = {
            "orderId": 1001,
            "symbol": "BTCUSDT",
            "status": "FILLED",
            "clientOrderId": "market_test",
            "origQty": "0.01",
            "executedQty": "0.01",
            "avgPrice": "60000.00",
            "type": "MARKET",
            "side": "BUY",
        }

        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.01"),
        )
        response = service.place_order(req)

        assert response.order_id == 1001
        assert response.status == "FILLED"
        assert response.executed_qty == "0.01"

        # Verify the params sent to client
        call_kwargs = mock_client.create_order.call_args[1]
        assert call_kwargs["symbol"] == "BTCUSDT"
        assert call_kwargs["side"] == "BUY"
        assert call_kwargs["type"] == "MARKET"
        assert call_kwargs["quantity"] == "0.010"
        assert "price" not in call_kwargs
        assert "timeInForce" not in call_kwargs

    def test_limit_order(self, service: OrderService, mock_client: MagicMock) -> None:
        mock_client.create_order.return_value = {
            "orderId": 1002,
            "symbol": "BTCUSDT",
            "status": "NEW",
            "clientOrderId": "limit_test",
            "origQty": "0.01",
            "executedQty": "0",
            "avgPrice": "0",
            "price": "60000.0",
            "type": "LIMIT",
            "side": "SELL",
            "timeInForce": "GTC",
        }

        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
            price=Decimal("60000"),
        )
        response = service.place_order(req)

        assert response.order_id == 1002
        assert response.status == "NEW"

        call_kwargs = mock_client.create_order.call_args[1]
        assert call_kwargs["price"] == "60000.00"
        assert call_kwargs["timeInForce"] == "GTC"

    def test_stop_limit_order(self, service: OrderService, mock_client: MagicMock) -> None:
        mock_client.create_order.return_value = {
            "orderId": 1003,
            "symbol": "BTCUSDT",
            "status": "NEW",
            "clientOrderId": "stop_test",
            "origQty": "0.01",
            "executedQty": "0",
            "avgPrice": "0",
            "price": "58000.0",
            "stopPrice": "59000.0",
            "type": "STOP",
            "side": "SELL",
            "timeInForce": "GTC",
        }

        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.STOP,
            quantity=Decimal("0.01"),
            price=Decimal("58000"),
            stop_price=Decimal("59000"),
        )
        response = service.place_order(req)

        assert response.order_id == 1003
        call_kwargs = mock_client.create_order.call_args[1]
        assert call_kwargs["stopPrice"] == "59000.00"


# ─── Validation Failures ────────────────────────────────────────────────────────

class TestValidationFailures:
    """Tests that validation errors propagate correctly through OrderService."""

    def test_limit_without_price(self, service: OrderService) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
        )
        with pytest.raises(ValidationError, match="Price is required"):
            service.place_order(req)

    def test_stop_without_stop_price(self, service: OrderService) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.STOP,
            quantity=Decimal("0.01"),
            price=Decimal("58000"),
        )
        with pytest.raises(ValidationError, match="Stop price"):
            service.place_order(req)


# ─── API Failure Propagation ─────────────────────────────────────────────────────

class TestAPIFailures:
    """Tests that API errors propagate correctly."""

    def test_api_error_logged_and_reraised(
        self, service: OrderService, mock_client: MagicMock
    ) -> None:
        mock_client.create_order.side_effect = APIError(
            code=-1121, msg="Invalid symbol.", http_status=400
        )

        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.01"),
        )
        with pytest.raises(APIError):
            service.place_order(req)
