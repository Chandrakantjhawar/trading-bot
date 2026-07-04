"""
Order placement service — the orchestration layer.

Sits between the CLI and the API client.  Responsibilities:

1. Accept a validated ``OrderRequest``.
2. Validate it against live exchange filters (via ``validators``).
3. Build the correct parameter dict for the order type.
4. Call ``client.create_order()`` and parse the result into an ``OrderResponse``.
5. Log every attempt, success, and failure with structured context.
"""

import logging
from typing import Any

from bot.client import BinanceFuturesClient
from bot.constants import OrderType, TimeInForce
from bot.exceptions import TradingBotError
from bot.models import OrderRequest, OrderResponse
from bot.validators import validate_order_request

logger = logging.getLogger(__name__)


class OrderService:
    """High-level order placement against Binance Futures.

    Args:
        client: An initialised ``BinanceFuturesClient``.
    """

    def __init__(self, client: BinanceFuturesClient) -> None:
        self._client = client

    def place_order(self, request: OrderRequest) -> OrderResponse:
        """Validate, send, and return the result of an order.

        Args:
            request: The order request from the CLI.

        Returns:
            An ``OrderResponse`` with the Binance server's response.

        Raises:
            ValidationError: If the request fails validation.
            APIError: If Binance rejects the order.
            AuthenticationError: If credentials are bad.
            NetworkError: If the API is unreachable.
        """
        # ── Validate & normalise ────────────────────────────────────────
        logger.info(
            "Order attempt: symbol=%s side=%s type=%s qty=%s price=%s stop=%s",
            request.symbol,
            request.side,
            request.order_type,
            request.quantity,
            request.price,
            request.stop_price,
        )

        normalised = validate_order_request(request, self._client)

        # ── Build params ────────────────────────────────────────────────
        params = self._build_params(normalised)

        # ── Send ────────────────────────────────────────────────────────
        try:
            raw = self._client.create_order(**params)
        except TradingBotError:
            logger.error(
                "Order FAILED: symbol=%s side=%s type=%s",
                normalised.symbol,
                normalised.side,
                normalised.order_type,
            )
            raise

        # ── Parse response ──────────────────────────────────────────────
        response = OrderResponse.model_validate(raw)

        logger.info(
            "Order SUCCESS: orderId=%s symbol=%s status=%s executedQty=%s avgPrice=%s",
            response.order_id,
            response.symbol,
            response.status,
            response.executed_qty,
            response.avg_price,
        )

        return response

    # ── Parameter builders ──────────────────────────────────────────────────

    def _build_params(self, req: OrderRequest) -> dict[str, Any]:
        """Dispatch to the correct parameter builder based on order type.

        Args:
            req: The normalised, validated order request.

        Returns:
            A dict of parameters ready for ``client.create_order()``.
        """
        if req.order_type == OrderType.MARKET:
            return self._build_market_params(req)
        elif req.order_type == OrderType.LIMIT:
            return self._build_limit_params(req)
        elif req.order_type == OrderType.STOP:
            return self._build_stop_limit_params(req)
        else:
            # Should never happen if validators did their job
            raise ValueError(f"Unsupported order type: {req.order_type}")

    @staticmethod
    def _build_market_params(req: OrderRequest) -> dict[str, Any]:
        """Build parameters for a MARKET order.

        MARKET orders require: symbol, side, type, quantity.
        They do NOT accept timeInForce or price.
        """
        return {
            "symbol": req.symbol,
            "side": req.side,
            "type": "MARKET",
            "quantity": str(req.quantity),
        }

    @staticmethod
    def _build_limit_params(req: OrderRequest) -> dict[str, Any]:
        """Build parameters for a LIMIT order.

        LIMIT orders require: symbol, side, type, quantity, price, timeInForce.
        """
        return {
            "symbol": req.symbol,
            "side": req.side,
            "type": "LIMIT",
            "quantity": str(req.quantity),
            "price": str(req.price),
            "timeInForce": req.time_in_force,
        }

    @staticmethod
    def _build_stop_limit_params(req: OrderRequest) -> dict[str, Any]:
        """Build parameters for a STOP (stop-limit) order.

        STOP orders require: symbol, side, type, quantity, price, stopPrice,
        timeInForce.  The ``stopPrice`` triggers the order, which then becomes
        a limit order at ``price``.
        """
        return {
            "symbol": req.symbol,
            "side": req.side,
            "type": "STOP",
            "quantity": str(req.quantity),
            "price": str(req.price),
            "stopPrice": str(req.stop_price),
            "timeInForce": req.time_in_force,
        }
