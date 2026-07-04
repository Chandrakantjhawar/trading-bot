"""
Input and order-parameter validators.

All validation functions are **pure** (no network side effects) once filters
have been fetched.  Monetary values use ``Decimal`` throughout to avoid
floating-point precision errors.

The main entry point is ``validate_order_request()``, which orchestrates all
checks and returns a normalised ``OrderRequest`` with Decimal-rounded values.
"""

import logging
from decimal import Decimal, InvalidOperation, ROUND_DOWN

from bot.client import BinanceFuturesClient
from bot.constants import OrderType
from bot.exceptions import ValidationError
from bot.models import OrderRequest, SymbolFilters

logger = logging.getLogger(__name__)


def validate_order_request(request: OrderRequest, client: BinanceFuturesClient) -> OrderRequest:
    """Validate and normalise an order request against live exchange filters.

    Performs the following checks in order:

    1. Symbol exists on the exchange.
    2. Quantity satisfies LOT_SIZE (min, max, step).
    3. For LIMIT / STOP orders: price satisfies PRICE_FILTER (min, max, tick).
    4. For LIMIT / STOP orders: ``quantity × price ≥ MIN_NOTIONAL``.
    5. LIMIT orders require a price.
    6. STOP orders require both ``price`` and ``stop_price``.

    Args:
        request: The raw order request from CLI input.
        client: A ``BinanceFuturesClient`` to fetch exchange info.

    Returns:
        A normalised ``OrderRequest`` with Decimal-rounded values.

    Raises:
        ValidationError: If any check fails, with a human-readable message.
    """
    # 1. Validate symbol (also fetches filters)
    filters = _validate_symbol(request.symbol, client)

    # 2. Validate and round quantity
    quantity = _validate_quantity(request.quantity, filters)

    # 3 & 4. Price validation (conditional on order type)
    price = request.price
    stop_price = request.stop_price

    if request.order_type in (OrderType.LIMIT, OrderType.STOP):
        if price is None:
            raise ValidationError(
                f"Price is required for {request.order_type} orders."
            )
        price = _validate_price(price, filters)
        _validate_min_notional(quantity, price, filters)

    if request.order_type == OrderType.STOP:
        if stop_price is None:
            raise ValidationError(
                "Stop price (--stop-price) is required for STOP orders."
            )
        stop_price = _validate_price(stop_price, filters, label="Stop price")

    # Return normalised request
    return OrderRequest(
        symbol=request.symbol.upper(),
        side=request.side,
        order_type=request.order_type,
        quantity=quantity,
        price=price,
        stop_price=stop_price,
        time_in_force=request.time_in_force,
    )


# ─── Individual validators ──────────────────────────────────────────────────────

def _validate_symbol(symbol: str, client: BinanceFuturesClient) -> SymbolFilters:
    """Verify that *symbol* exists and return its filters.

    Raises:
        ValidationError: If the symbol is not found.
    """
    try:
        filters = client.get_symbol_filters(symbol.upper())
    except Exception as exc:
        logger.warning("Symbol validation failed for '%s': %s", symbol, exc)
        raise ValidationError(
            f"Unknown symbol '{symbol.upper()}' — is it listed on USDT-M Futures?"
        ) from exc
    logger.debug("Symbol '%s' validated — filters loaded.", symbol.upper())
    return filters


def _validate_quantity(quantity: Decimal, filters: SymbolFilters) -> Decimal:
    """Validate and round *quantity* against the LOT_SIZE filter.

    Args:
        quantity: The requested order quantity.
        filters: Exchange filters for the symbol.

    Returns:
        The Decimal-rounded quantity.

    Raises:
        ValidationError: If quantity is out of range or otherwise invalid.
    """
    lot = filters.lot_size

    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")

    if quantity < lot.min_qty:
        raise ValidationError(
            f"Quantity {quantity} is below minimum {lot.min_qty} for {filters.symbol}."
        )

    if lot.max_qty > 0 and quantity > lot.max_qty:
        raise ValidationError(
            f"Quantity {quantity} exceeds maximum {lot.max_qty} for {filters.symbol}."
        )

    # Round down to the nearest valid step
    if lot.step_size > 0:
        rounded = _round_step(quantity, lot.step_size)
        if rounded != quantity:
            logger.debug(
                "Quantity rounded from %s to %s (step_size=%s)",
                quantity, rounded, lot.step_size,
            )
        quantity = rounded

    return quantity


def _validate_price(
    price: Decimal,
    filters: SymbolFilters,
    label: str = "Price",
) -> Decimal:
    """Validate and round *price* against the PRICE_FILTER.

    Args:
        price: The requested order price.
        filters: Exchange filters for the symbol.
        label: Human-readable name for error messages (e.g. "Price", "Stop price").

    Returns:
        The Decimal-rounded price.

    Raises:
        ValidationError: If price is out of range.
    """
    pf = filters.price_filter

    if price <= 0:
        raise ValidationError(f"{label} must be greater than zero.")

    if pf.min_price > 0 and price < pf.min_price:
        raise ValidationError(
            f"{label} {price} is below minimum {pf.min_price} for {filters.symbol}."
        )

    if pf.max_price > 0 and price > pf.max_price:
        raise ValidationError(
            f"{label} {price} exceeds maximum {pf.max_price} for {filters.symbol}."
        )

    # Round down to the nearest valid tick
    if pf.tick_size > 0:
        rounded = _round_step(price, pf.tick_size)
        if rounded != price:
            logger.debug(
                "%s rounded from %s to %s (tick_size=%s)",
                label, price, rounded, pf.tick_size,
            )
        price = rounded

    return price


def _validate_min_notional(
    quantity: Decimal,
    price: Decimal,
    filters: SymbolFilters,
) -> None:
    """Check that ``quantity × price ≥ MIN_NOTIONAL``.

    Raises:
        ValidationError: If the notional value is too low.
    """
    notional = quantity * price
    min_notional = filters.min_notional.notional
    if notional < min_notional:
        raise ValidationError(
            f"Order notional value ({notional}) is below minimum {min_notional} "
            f"for {filters.symbol}. Increase quantity or price."
        )


# ─── Helpers ────────────────────────────────────────────────────────────────────

def _round_step(value: Decimal, step: Decimal) -> Decimal:
    """Round *value* down to the nearest multiple of *step*.

    Uses ``ROUND_DOWN`` to avoid exceeding the user's intended quantity/price.

    >>> _round_step(Decimal("0.12345"), Decimal("0.001"))
    Decimal('0.123')
    """
    if step <= 0:
        return value
    return (value // step) * step


def parse_decimal(value: str, field_name: str) -> Decimal:
    """Parse a string into a ``Decimal``, raising ``ValidationError`` on failure.

    Args:
        value: The string to parse.
        field_name: Human-readable field name for error messages.

    Returns:
        The parsed ``Decimal``.

    Raises:
        ValidationError: If the string is not a valid number.
    """
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            f"Invalid {field_name}: '{value}' is not a valid number."
        ) from exc
