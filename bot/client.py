"""
Binance Futures Testnet REST API client.

This is the **only** module that knows about HTTP, HMAC signing, and the
base URL.  It exposes a clean interface to the rest of the application:

- ``get_exchange_info()`` — cached exchange metadata
- ``get_symbol_filters(symbol)`` — parsed trading-rule filters for one symbol
- ``get_server_time()`` — server timestamp (useful for clock-drift checks)
- ``create_order(**params)`` — place a signed order (**never** auto-retried)

Read-only GET endpoints are retried with exponential backoff via
``tenacity``.  Order-placement POSTs are **not** retried to avoid the
risk of duplicate orders.
"""

import logging
import time
from decimal import Decimal
from typing import Any, Optional

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from bot.config import Settings
from bot.constants import ENDPOINT_EXCHANGE_INFO, ENDPOINT_ORDER, ENDPOINT_SERVER_TIME
from bot.exceptions import APIError, AuthenticationError, NetworkError
from bot.models import LotSizeFilter, MinNotionalFilter, PriceFilter, SymbolFilters
from bot.utils import build_query_string, generate_signature, get_timestamp, redact_params

logger = logging.getLogger(__name__)

# Binance error codes that indicate an auth problem
_AUTH_ERROR_CODES = {-2014, -2015}


class BinanceFuturesClient:
    """Low-level REST client for Binance USDT-M Futures.

    Args:
        settings: Application settings (API key, secret, base URL, etc.).
    """

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.binance_api_key
        self._api_secret = settings.binance_secret_key
        self._base_url = settings.binance_base_url.rstrip("/")
        self._timeout = settings.request_timeout
        self._recv_window = settings.recv_window
        self._session = requests.Session()
        self._session.headers.update({
            "X-MBX-APIKEY": self._api_key,
            "Content-Type": "application/x-www-form-urlencoded",
        })

        # In-process cache for exchange info (populated on first call)
        self._exchange_info_cache: Optional[dict[str, Any]] = None
        self._symbol_filters_cache: dict[str, SymbolFilters] = {}

    # ── Public read-only endpoints (retried) ────────────────────────────────

    @retry(
        retry=retry_if_exception_type(NetworkError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def get_exchange_info(self) -> dict[str, Any]:
        """Fetch and cache the full ``/fapi/v1/exchangeInfo`` response.

        Returns:
            The parsed JSON response as a dict.

        Raises:
            NetworkError: If the API is unreachable after 3 attempts.
            APIError: If Binance returns a non-2xx response with an error body.
        """
        if self._exchange_info_cache is not None:
            return self._exchange_info_cache

        data = self._request("GET", ENDPOINT_EXCHANGE_INFO, signed=False)
        self._exchange_info_cache = data
        return data

    @retry(
        retry=retry_if_exception_type(NetworkError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def get_server_time(self) -> int:
        """Return the Binance server time in milliseconds.

        Useful for diagnosing clock-drift errors (``-1021``).

        Raises:
            NetworkError: If unreachable.
        """
        data = self._request("GET", ENDPOINT_SERVER_TIME, signed=False)
        return int(data["serverTime"])

    def get_symbol_filters(self, symbol: str) -> SymbolFilters:
        """Return the parsed trading-rule filters for *symbol*.

        Results are cached in-process after the first resolution.

        Args:
            symbol: The trading pair (e.g. ``"BTCUSDT"``).

        Returns:
            A ``SymbolFilters`` instance.

        Raises:
            APIError: If the symbol is not found in ``exchangeInfo``.
        """
        upper = symbol.upper()
        if upper in self._symbol_filters_cache:
            return self._symbol_filters_cache[upper]

        exchange_info = self.get_exchange_info()
        for sym_info in exchange_info.get("symbols", []):
            if sym_info.get("symbol") == upper:
                filters = self._parse_filters(upper, sym_info)
                self._symbol_filters_cache[upper] = filters
                return filters

        raise APIError(
            code=-1121,
            msg=f"Unknown symbol '{upper}' — is it listed on USDT-M Futures?",
            http_status=400,
        )

    # ── Order placement (never retried) ─────────────────────────────────────

    def create_order(self, **params: Any) -> dict[str, Any]:
        """Place a signed order via ``POST /fapi/v1/order``.

        This method is deliberately **not** retried — a blind retry risks
        placing the same order twice.

        Args:
            **params: Order parameters (symbol, side, type, quantity, etc.).

        Returns:
            The parsed JSON order response.

        Raises:
            APIError: If Binance rejects the order.
            AuthenticationError: If credentials are invalid.
            NetworkError: If the API is unreachable.
        """
        return self._request("POST", ENDPOINT_ORDER, params=params, signed=True)

    # ── Internal request machinery ──────────────────────────────────────────

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict[str, Any]] = None,
        signed: bool = False,
    ) -> dict[str, Any]:
        """Execute an HTTP request against the Binance Futures API.

        Args:
            method: HTTP method (``"GET"`` or ``"POST"``).
            endpoint: API path (e.g. ``"/fapi/v1/order"``).
            params: Query/body parameters.
            signed: Whether to attach timestamp + HMAC signature.

        Returns:
            The parsed JSON response body.

        Raises:
            NetworkError: On connection / timeout failures.
            AuthenticationError: On Binance auth-error codes.
            APIError: On any other Binance error response.
        """
        url = f"{self._base_url}{endpoint}"
        params = dict(params) if params else {}

        # Strip None values
        params = {k: v for k, v in params.items() if v is not None}

        if signed:
            params["timestamp"] = get_timestamp()
            params["recvWindow"] = self._recv_window
            query_string = build_query_string(params)
            params["signature"] = generate_signature(query_string, self._api_secret)

        # ── Log the outgoing request (redacted) ─────────────────────────
        logger.info(
            "API request: %s %s | params=%s",
            method,
            endpoint,
            redact_params(params),
        )
        start = time.monotonic()

        try:
            if method == "GET":
                response = self._session.get(url, params=params, timeout=self._timeout)
            else:
                response = self._session.post(url, data=params, timeout=self._timeout)
        except requests.exceptions.ConnectionError as exc:
            logger.error("Network error reaching %s: %s", url, exc)
            raise NetworkError(
                f"Could not connect to {self._base_url} — check your network connection."
            ) from exc
        except requests.exceptions.Timeout as exc:
            logger.error("Request timed out: %s %s", method, url)
            raise NetworkError(
                f"Request to {endpoint} timed out after {self._timeout}s."
            ) from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Unexpected request error: %s", exc)
            raise NetworkError(str(exc)) from exc

        elapsed_ms = (time.monotonic() - start) * 1000

        # ── Log the response ────────────────────────────────────────────
        logger.info(
            "API response: %s %s | status=%d | latency=%.1fms | body=%s",
            method,
            endpoint,
            response.status_code,
            elapsed_ms,
            response.text[:2000],  # cap very large bodies
        )

        return self._handle_response(response, endpoint)

    def _handle_response(self, response: requests.Response, endpoint: str) -> dict[str, Any]:
        """Parse a Binance API response, raising on errors.

        Args:
            response: The ``requests.Response`` object.
            endpoint: The endpoint path (for error messages).

        Returns:
            The parsed JSON body as a dict.

        Raises:
            AuthenticationError: For Binance auth codes (-2014, -2015).
            APIError: For any other Binance error.
        """
        try:
            data = response.json()
        except ValueError:
            # Non-JSON response (rare but possible on 5xx)
            if response.status_code >= 500:
                raise APIError(
                    code=-1,
                    msg=(
                        f"Binance returned HTTP {response.status_code} with a "
                        f"non-JSON body on {endpoint}. Order state is unconfirmed "
                        f"— check before retrying."
                    ),
                    http_status=response.status_code,
                )
            raise APIError(
                code=-1,
                msg=f"Unexpected non-JSON response (HTTP {response.status_code}).",
                http_status=response.status_code,
            )

        # Binance error responses contain a top-level "code" key
        if "code" in data and int(data["code"]) < 0:
            code = int(data["code"])
            msg = data.get("msg", "Unknown error")

            logger.error(
                "Binance error on %s: code=%d msg=%s",
                endpoint,
                code,
                msg,
            )

            if code in _AUTH_ERROR_CODES:
                raise AuthenticationError(f"Binance auth error {code}: {msg}")

            raise APIError(code=code, msg=msg, http_status=response.status_code)

        # Non-2xx without a Binance error body
        if not response.ok:
            raise APIError(
                code=-1,
                msg=f"HTTP {response.status_code} on {endpoint}",
                http_status=response.status_code,
            )

        return data

    # ── Filter parsing ──────────────────────────────────────────────────────

    @staticmethod
    def _parse_filters(symbol: str, sym_info: dict[str, Any]) -> SymbolFilters:
        """Extract LOT_SIZE, PRICE_FILTER, and MIN_NOTIONAL from symbol info.

        Args:
            symbol: The trading pair name.
            sym_info: The symbol entry from ``exchangeInfo["symbols"]``.

        Returns:
            A ``SymbolFilters`` instance.
        """
        lot_size_data: dict[str, Any] = {}
        price_filter_data: dict[str, Any] = {}
        min_notional_data: dict[str, Any] = {}

        for f in sym_info.get("filters", []):
            filter_type = f.get("filterType", "")
            if filter_type == "LOT_SIZE":
                lot_size_data = f
            elif filter_type == "PRICE_FILTER":
                price_filter_data = f
            elif filter_type == "MIN_NOTIONAL":
                min_notional_data = f

        parsed_lot_size = LotSizeFilter(
            minQty=lot_size_data.get("minQty", "0.001"),
            maxQty=lot_size_data.get("maxQty", "1000"),
            stepSize=lot_size_data.get("stepSize", "0.001"),
        )
        parsed_price_filter = PriceFilter(
            minPrice=price_filter_data.get("minPrice", "0.01"),
            maxPrice=price_filter_data.get("maxPrice", "1000000"),
            tickSize=price_filter_data.get("tickSize", "0.01"),
        )
        parsed_min_notional = MinNotionalFilter(
            notional=Decimal(min_notional_data.get("notional", "5")),
        )

        return SymbolFilters(
            symbol=symbol,
            lot_size=parsed_lot_size,
            price_filter=parsed_price_filter,
            min_notional=parsed_min_notional,
        )
