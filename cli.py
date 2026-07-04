"""
CLI entry point for the Binance Futures Testnet Trading Bot.

Uses **Typer** for argument parsing and **Rich** for formatted output.
All business logic is delegated to the ``bot`` package — this module handles
only argument parsing, presentation, and top-level exception mapping.

Usage examples::

    # Market buy
    python cli.py place --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001

    # Limit sell
    python cli.py place --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.001 --price 150000

    # Stop-limit sell (bonus)
    python cli.py place --symbol BTCUSDT --side SELL --type STOP --quantity 0.001 \\
                        --price 58000 --stop-price 59000

    # Dry run (print request without sending)
    python cli.py place --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001 --dry-run
"""


from decimal import Decimal, InvalidOperation
from typing import Optional
from urllib.parse import urlparse

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from bot.config import load_settings
from bot.client import BinanceFuturesClient
from bot.constants import (
    OrderSide,
    OrderType,
    TimeInForce,
    RECOGNISED_TESTNET_HOSTS,
)
from bot.exceptions import (
    TradingBotError,
    ValidationError,
    APIError,
    AuthenticationError,
    NetworkError,
    ConfigurationError,
)
from bot.logging_config import setup_logging
from bot.models import OrderRequest, OrderResponse
from bot.orders import OrderService

# ─── Typer / Rich setup ─────────────────────────────────────────────────────────

app = typer.Typer(
    name="trading-bot",
    help="Binance Futures Testnet Trading Bot — place MARKET, LIMIT, and STOP orders.",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()
err_console = Console(stderr=True)


# ─── CLI command ─────────────────────────────────────────────────────────────────

@app.command()
def place(
    symbol: str = typer.Option(
        ...,
        "--symbol",
        "-s",
        help="Trading pair (e.g. BTCUSDT).",
    ),
    side: str = typer.Option(
        ...,
        "--side",
        help="Order side: BUY or SELL.",
    ),
    order_type: str = typer.Option(
        ...,
        "--type",
        "-t",
        help="Order type: MARKET, LIMIT, or STOP.",
    ),
    quantity: str = typer.Option(
        ...,
        "--quantity",
        "-q",
        help="Order quantity (e.g. 0.001).",
    ),
    price: Optional[str] = typer.Option(
        None,
        "--price",
        "-p",
        help="Limit price (required for LIMIT and STOP orders).",
    ),
    stop_price: Optional[str] = typer.Option(
        None,
        "--stop-price",
        help="Stop trigger price (required for STOP orders).",
    ),
    time_in_force: str = typer.Option(
        "GTC",
        "--tif",
        help="Time-in-force: GTC, IOC, or FOK (default: GTC).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Print the order request without actually sending it.",
    ),
) -> None:
    """Place an order on Binance Futures Testnet.

    Validates all inputs, sends the order, and displays the result.
    """
    try:
        # ── Init logging (safe default, overridden later if config loads) ──
        setup_logging("DEBUG")

        # ── Parse & validate CLI inputs ─────────────────────────────────
        parsed_side = _parse_enum(side, OrderSide, "side")
        parsed_type = _parse_enum(order_type, OrderType, "type")
        parsed_tif = _parse_enum(time_in_force, TimeInForce, "time-in-force")
        parsed_qty = _parse_decimal(quantity, "quantity")
        parsed_price = _parse_decimal(price, "price") if price else None
        parsed_stop = _parse_decimal(stop_price, "stop-price") if stop_price else None

        # Build OrderRequest
        request = OrderRequest(
            symbol=symbol.upper(),
            side=parsed_side,
            order_type=parsed_type,
            quantity=parsed_qty,
            price=parsed_price,
            stop_price=parsed_stop,
            time_in_force=parsed_tif,
        )

        # ── Print request summary ───────────────────────────────────────
        _print_request_summary(request)

        if dry_run:
            console.print(
                Panel(
                    "[bold yellow]DRY RUN[/bold yellow] - order was NOT sent.",
                    border_style="yellow",
                )
            )
            raise typer.Exit(0)

        # ── Load config (only needed for real orders) ───────────────────
        settings = load_settings()
        setup_logging(settings.log_level)

        # ── Safety guard: non-testnet URL ───────────────────────────────
        _check_base_url_safety(settings.binance_base_url)

        # ── Place the order ─────────────────────────────────────────────
        client = BinanceFuturesClient(settings)
        service = OrderService(client)

        with console.status("[bold cyan]Placing order...[/bold cyan]"):
            response = service.place_order(request)

        # ── Print response ──────────────────────────────────────────────
        _print_response_summary(response)
        console.print(
            Panel(
                f"[bold green][OK] Order placed successfully![/bold green]\n"
                f"  Order ID: [bold]{response.order_id}[/bold]  |  "
                f"Status: [bold]{response.status}[/bold]",
                border_style="green",
            )
        )

    except ValidationError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Validation Error[/bold red]\n{exc.message}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except AuthenticationError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Authentication Error[/bold red]\n{exc.message}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except APIError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] API Error (code {exc.code})[/bold red]\n{exc.msg}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except NetworkError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Network Error[/bold red]\n{exc.message}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except ConfigurationError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Configuration Error[/bold red]\n{exc.message}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except TradingBotError as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Error[/bold red]\n{exc.message}",
                border_style="red",
            )
        )
        raise typer.Exit(1)

    except typer.Exit:
        raise  # Let Typer handle its own exits

    except Exception as exc:
        err_console.print(
            Panel(
                f"[bold red][X] Unexpected Error[/bold red]\n"
                f"An unexpected error occurred. See [bold]logs/trading_bot.log[/bold] for details.\n"
                f"({type(exc).__name__}: {exc})",
                border_style="red",
            )
        )
        import logging
        logging.getLogger(__name__).exception("Unhandled exception in CLI")
        raise typer.Exit(2)


# ─── Output helpers ──────────────────────────────────────────────────────────────

def _print_request_summary(request: OrderRequest) -> None:
    """Print a Rich table summarising the order request."""
    table = Table(title="Order Request Summary", show_header=False, border_style="cyan")
    table.add_column("Field", style="bold", width=16)
    table.add_column("Value")

    table.add_row("Symbol", request.symbol)
    table.add_row("Side", _colorize_side(request.side))
    table.add_row("Type", request.order_type)
    table.add_row("Quantity", str(request.quantity))

    if request.price is not None:
        table.add_row("Price", str(request.price))
    if request.stop_price is not None:
        table.add_row("Stop Price", str(request.stop_price))

    if request.order_type in (OrderType.LIMIT, OrderType.STOP):
        table.add_row("Time in Force", request.time_in_force)

    console.print(table)
    console.print()


def _print_response_summary(response: OrderResponse) -> None:
    """Print a Rich table summarising the order response."""
    table = Table(title="Order Response", show_header=False, border_style="green")
    table.add_column("Field", style="bold", width=18)
    table.add_column("Value")

    table.add_row("Order ID", str(response.order_id))
    table.add_row("Client Order ID", response.client_order_id)
    table.add_row("Symbol", response.symbol)
    table.add_row("Status", _colorize_status(response.status))
    table.add_row("Side", _colorize_side(response.side))
    table.add_row("Type", response.type)
    table.add_row("Original Qty", response.orig_qty)
    table.add_row("Executed Qty", response.executed_qty)
    table.add_row("Avg Price", response.avg_price if response.avg_price != "0" else "-")
    table.add_row("Price", response.price if response.price != "0" else "-")

    if response.stop_price and response.stop_price != "0":
        table.add_row("Stop Price", response.stop_price)

    table.add_row("Time in Force", response.time_in_force)

    console.print(table)
    console.print()


def _colorize_side(side: str) -> str:
    """Return a Rich-colored side string."""
    if side == "BUY":
        return "[bold green]BUY[/bold green]"
    return "[bold red]SELL[/bold red]"


def _colorize_status(status: str) -> str:
    """Return a Rich-colored status string."""
    color_map = {
        "NEW": "cyan",
        "FILLED": "green",
        "PARTIALLY_FILLED": "yellow",
        "CANCELED": "red",
        "REJECTED": "red",
        "EXPIRED": "red",
    }
    color = color_map.get(status, "white")
    return f"[bold {color}]{status}[/bold {color}]"


# ─── Input parsing helpers ───────────────────────────────────────────────────────

def _parse_enum(value: str, enum_cls: type, field_name: str):
    """Parse a string into an enum member, raising ``ValidationError`` on failure."""
    upper = value.upper()
    try:
        return enum_cls(upper)
    except ValueError:
        valid = ", ".join(m.value for m in enum_cls)
        raise ValidationError(
            f"Invalid {field_name}: '{value}'. Must be one of: {valid}"
        )


def _parse_decimal(value: str, field_name: str) -> Decimal:
    """Parse a string into a Decimal, raising ``ValidationError`` on failure."""
    try:
        d = Decimal(value)
    except (InvalidOperation, ValueError):
        raise ValidationError(
            f"Invalid {field_name}: '{value}' is not a valid number."
        )
    if d <= 0:
        raise ValidationError(f"{field_name} must be greater than zero.")
    return d


def _check_base_url_safety(base_url: str) -> None:
    """Warn if the base URL is not a recognised testnet/demo host.

    This is a guard against accidentally trading real funds.
    """
    parsed = urlparse(base_url)
    host = parsed.hostname or ""
    if host not in RECOGNISED_TESTNET_HOSTS:
        err_console.print(
            Panel(
                f"[bold yellow][!] WARNING[/bold yellow]\n"
                f"Base URL '{base_url}' is not a recognised testnet host.\n"
                f"Recognised hosts: {', '.join(sorted(RECOGNISED_TESTNET_HOSTS))}\n\n"
                f"Ensure you are not trading real funds by mistake!",
                border_style="yellow",
            )
        )


# ─── Entry point ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app()
