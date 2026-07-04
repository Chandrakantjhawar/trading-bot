"""
Pydantic data models for order requests, responses, and exchange filters.

All monetary values (quantity, price) use ``Decimal`` to avoid floating-point
precision issues that cause Binance to reject orders with "-1111 Precision
is over the maximum".
"""

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from bot.constants import OrderSide, OrderType, TimeInForce


# ─── Exchange Filter Models ─────────────────────────────────────────────────────

class LotSizeFilter(BaseModel):
    """LOT_SIZE filter from ``exchangeInfo`` — constrains order quantity."""
    min_qty: Decimal = Field(alias="minQty")
    max_qty: Decimal = Field(alias="maxQty")
    step_size: Decimal = Field(alias="stepSize")

    model_config = {"populate_by_name": True}


class PriceFilter(BaseModel):
    """PRICE_FILTER from ``exchangeInfo`` — constrains order price."""
    min_price: Decimal = Field(alias="minPrice")
    max_price: Decimal = Field(alias="maxPrice")
    tick_size: Decimal = Field(alias="tickSize")

    model_config = {"populate_by_name": True}


class MinNotionalFilter(BaseModel):
    """MIN_NOTIONAL filter — minimum ``quantity × price`` value."""
    notional: Decimal = Field(default=Decimal("5"))

    model_config = {"populate_by_name": True}


class SymbolFilters(BaseModel):
    """Aggregated trading-rule filters for a single symbol."""
    symbol: str
    lot_size: LotSizeFilter
    price_filter: PriceFilter
    min_notional: MinNotionalFilter


# ─── Order Request ──────────────────────────────────────────────────────────────

class OrderRequest(BaseModel):
    """Validated, normalised order request ready to be sent to the API.

    ``price`` is required for LIMIT and STOP orders.
    ``stop_price`` is required for STOP orders only.
    ``time_in_force`` defaults to GTC for limit-style orders.
    """
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    time_in_force: TimeInForce = TimeInForce.GTC

    model_config = {"use_enum_values": True}


# ─── Order Response ─────────────────────────────────────────────────────────────

class OrderResponse(BaseModel):
    """Parsed response from a successful ``POST /fapi/v1/order`` call.

    Fields use Binance's camelCase names as aliases so the raw JSON can be
    parsed directly, while Python code uses snake_case attributes.
    """
    order_id: int = Field(alias="orderId")
    symbol: str
    status: str
    client_order_id: str = Field(alias="clientOrderId")
    price: str = "0"
    avg_price: str = Field(default="0", alias="avgPrice")
    orig_qty: str = Field(alias="origQty")
    executed_qty: str = Field(default="0", alias="executedQty")
    cum_qty: str = Field(default="0", alias="cumQty")
    cum_quote: str = Field(default="0", alias="cumQuote")
    time_in_force: str = Field(default="GTC", alias="timeInForce")
    type: str = ""
    side: str = ""
    stop_price: str = Field(default="0", alias="stopPrice")
    update_time: int = Field(default=0, alias="updateTime")

    model_config = {"populate_by_name": True}
