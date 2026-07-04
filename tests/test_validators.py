"""
Tests for ``bot.validators``.

All tests are pure and do not make network calls — exchange filters are
constructed directly as ``SymbolFilters`` instances.
"""

import pytest
from decimal import Decimal
from unittest.mock import MagicMock

from bot.constants import OrderSide, OrderType, TimeInForce
from bot.exceptions import ValidationError
from bot.models import (
    LotSizeFilter,
    MinNotionalFilter,
    OrderRequest,
    PriceFilter,
    SymbolFilters,
)
from bot.validators import (
    validate_order_request,
    _validate_quantity,
    _validate_price,
    _validate_min_notional,
    _round_step,
    parse_decimal,
)


# ─── Fixtures ────────────────────────────────────────────────────────────────────

@pytest.fixture
def btcusdt_filters() -> SymbolFilters:
    """Realistic BTCUSDT filters."""
    return SymbolFilters(
        symbol="BTCUSDT",
        lot_size=LotSizeFilter(minQty="0.001", maxQty="1000", stepSize="0.001"),
        price_filter=PriceFilter(minPrice="0.01", maxPrice="1000000", tickSize="0.10"),
        min_notional=MinNotionalFilter(notional=Decimal("5")),
    )


@pytest.fixture
def mock_client(btcusdt_filters: SymbolFilters) -> MagicMock:
    """Mock BinanceFuturesClient that returns BTCUSDT filters."""
    client = MagicMock()
    client.get_symbol_filters.return_value = btcusdt_filters
    return client


# ─── _round_step ─────────────────────────────────────────────────────────────────

class TestRoundStep:
    """Tests for the step-rounding helper."""

    def test_exact_multiple(self) -> None:
        assert _round_step(Decimal("0.003"), Decimal("0.001")) == Decimal("0.003")

    def test_round_down(self) -> None:
        assert _round_step(Decimal("0.0035"), Decimal("0.001")) == Decimal("0.003")

    def test_large_step(self) -> None:
        assert _round_step(Decimal("12.34"), Decimal("5")) == Decimal("10")

    def test_zero_step(self) -> None:
        """Zero step returns the value unchanged."""
        assert _round_step(Decimal("1.234"), Decimal("0")) == Decimal("1.234")


# ─── _validate_quantity ──────────────────────────────────────────────────────────

class TestValidateQuantity:
    """Tests for quantity validation against LOT_SIZE."""

    def test_valid_quantity(self, btcusdt_filters: SymbolFilters) -> None:
        result = _validate_quantity(Decimal("0.01"), btcusdt_filters)
        assert result == Decimal("0.01")

    def test_quantity_rounded_to_step(self, btcusdt_filters: SymbolFilters) -> None:
        result = _validate_quantity(Decimal("0.0125"), btcusdt_filters)
        assert result == Decimal("0.012")

    def test_zero_quantity_rejected(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="greater than zero"):
            _validate_quantity(Decimal("0"), btcusdt_filters)

    def test_negative_quantity_rejected(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="greater than zero"):
            _validate_quantity(Decimal("-1"), btcusdt_filters)

    def test_below_minimum(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="below minimum"):
            _validate_quantity(Decimal("0.0001"), btcusdt_filters)

    def test_above_maximum(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="exceeds maximum"):
            _validate_quantity(Decimal("5000"), btcusdt_filters)


# ─── _validate_price ─────────────────────────────────────────────────────────────

class TestValidatePrice:
    """Tests for price validation against PRICE_FILTER."""

    def test_valid_price(self, btcusdt_filters: SymbolFilters) -> None:
        result = _validate_price(Decimal("60000.50"), btcusdt_filters)
        assert result == Decimal("60000.50")

    def test_price_rounded_to_tick(self, btcusdt_filters: SymbolFilters) -> None:
        result = _validate_price(Decimal("60000.55"), btcusdt_filters)
        assert result == Decimal("60000.50")

    def test_zero_price_rejected(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="greater than zero"):
            _validate_price(Decimal("0"), btcusdt_filters)

    def test_above_maximum_price(self, btcusdt_filters: SymbolFilters) -> None:
        with pytest.raises(ValidationError, match="exceeds maximum"):
            _validate_price(Decimal("2000000"), btcusdt_filters)


# ─── _validate_min_notional ──────────────────────────────────────────────────────

class TestValidateMinNotional:
    """Tests for minimum notional validation."""

    def test_valid_notional(self, btcusdt_filters: SymbolFilters) -> None:
        # 0.001 × 60000 = 60 > 5
        _validate_min_notional(Decimal("0.001"), Decimal("60000"), btcusdt_filters)

    def test_below_min_notional(self, btcusdt_filters: SymbolFilters) -> None:
        # 0.001 × 1 = 0.001 < 5
        with pytest.raises(ValidationError, match="below minimum"):
            _validate_min_notional(Decimal("0.001"), Decimal("1"), btcusdt_filters)


# ─── validate_order_request (integration) ────────────────────────────────────────

class TestValidateOrderRequest:
    """Integration tests for the top-level validation function."""

    def test_valid_market_order(self, mock_client: MagicMock) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.01"),
        )
        result = validate_order_request(req, mock_client)
        assert result.symbol == "BTCUSDT"
        assert result.quantity == Decimal("0.01")

    def test_valid_limit_order(self, mock_client: MagicMock) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
            price=Decimal("60000"),
        )
        result = validate_order_request(req, mock_client)
        assert result.price == Decimal("60000")

    def test_limit_order_missing_price(self, mock_client: MagicMock) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
        )
        with pytest.raises(ValidationError, match="Price is required"):
            validate_order_request(req, mock_client)

    def test_stop_order_missing_stop_price(self, mock_client: MagicMock) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.STOP,
            quantity=Decimal("0.01"),
            price=Decimal("58000"),
        )
        with pytest.raises(ValidationError, match="Stop price"):
            validate_order_request(req, mock_client)

    def test_valid_stop_order(self, mock_client: MagicMock) -> None:
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.STOP,
            quantity=Decimal("0.01"),
            price=Decimal("58000"),
            stop_price=Decimal("59000"),
        )
        result = validate_order_request(req, mock_client)
        assert result.stop_price == Decimal("59000")


# ─── parse_decimal ───────────────────────────────────────────────────────────────

class TestParseDecimal:
    """Tests for the decimal parser."""

    def test_valid_number(self) -> None:
        assert parse_decimal("3.14", "test") == Decimal("3.14")

    def test_invalid_string(self) -> None:
        with pytest.raises(ValidationError, match="not a valid number"):
            parse_decimal("abc", "test")

    def test_empty_string(self) -> None:
        with pytest.raises(ValidationError, match="not a valid number"):
            parse_decimal("", "test")
