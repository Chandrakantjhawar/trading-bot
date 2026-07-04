# Binance Futures Testnet Trading Bot

A modular Python CLI application for placing **Market**, **Limit**, and **Stop-Limit** orders on Binance USDT-M Futures Testnet, with structured logging, input validation, and comprehensive error handling.

---

## Features

- **Order types**: Market, Limit, and Stop-Limit (bonus)
- **Both sides**: BUY and SELL
- **Rich CLI output**: Colored request/response tables, success/failure banners
- **Dry-run mode**: Preview orders without sending
- **Input validation**: Symbol, quantity (LOT_SIZE), price (PRICE_FILTER), notional (MIN_NOTIONAL) — all via `Decimal` to avoid precision errors
- **Structured logging**: Rotating log file with API request/response details, latency, and errors — secrets are never logged
- **Custom exceptions**: `ValidationError`, `APIError`, `AuthenticationError`, `NetworkError`, `ConfigurationError`
- **Safety guard**: Warns if base URL is not a recognised testnet host
- **Retry logic**: GET endpoints retry with exponential backoff; POST (order placement) is never retried

---

## Prerequisites

- **Python 3.10+** (tested with 3.11+)
- **Binance Futures Testnet account** — [Register here](https://testnet.binancefuture.com)
- **API credentials** — Generate API Key and Secret from the testnet dashboard

---

## Installation

```bash
# 1. Clone the repository
git clone <repo-url>
cd trading_bot

# 2. Create a virtual environment
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure credentials
copy .env.example .env
# Edit .env and fill in your BINANCE_API_KEY and BINANCE_SECRET_KEY
```

---

## Configuration

All configuration is done via environment variables (or a `.env` file):

| Variable | Required | Default | Description |
|---|---|---|---|
| `BINANCE_API_KEY` | ✅ | — | Your testnet API key |
| `BINANCE_SECRET_KEY` | ✅ | — | Your testnet API secret |
| `BINANCE_BASE_URL` | ❌ | `https://testnet.binancefuture.com` | API base URL |
| `REQUEST_TIMEOUT` | ❌ | `10` | HTTP timeout in seconds |
| `RECV_WINDOW` | ❌ | `5000` | Timestamp tolerance (ms) |
| `LOG_LEVEL` | ❌ | `DEBUG` | Logging level |

> **Security**: API credentials are **never** accepted as CLI arguments (they leak into shell history). They are **never** written to log files.

---

## Usage

### Place a Market Order

```bash
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001
```

### Place a Limit Order

```bash
python cli.py --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.001 --price 150000
```

### Place a Stop-Limit Order (Bonus)

```bash
python cli.py --symbol BTCUSDT --side SELL --type STOP --quantity 0.001 --price 58000 --stop-price 59000
```

### Dry Run (Preview Without Sending)

```bash
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001 --dry-run
```

### View Help

```bash
python cli.py --help
```

---

## CLI Options

| Option | Short | Required | Description |
|---|---|---|---|
| `--symbol` | `-s` | ✅ | Trading pair (e.g. `BTCUSDT`) |
| `--side` | | ✅ | `BUY` or `SELL` |
| `--type` | `-t` | ✅ | `MARKET`, `LIMIT`, or `STOP` |
| `--quantity` | `-q` | ✅ | Order quantity (e.g. `0.001`) |
| `--price` | `-p` | For LIMIT/STOP | Limit price |
| `--stop-price` | | For STOP | Stop trigger price |
| `--tif` | | ❌ | Time-in-force: `GTC` (default), `IOC`, `FOK` |
| `--dry-run` | | ❌ | Preview order without sending |

---

## Project Structure

```
trading_bot/
├── bot/
│   ├── __init__.py          # Package marker + version
│   ├── client.py            # Binance REST client (signing, HTTP, retries)
│   ├── config.py            # Pydantic settings from .env
│   ├── constants.py         # Enums (OrderSide, OrderType, TimeInForce) + endpoints
│   ├── exceptions.py        # Custom exception hierarchy
│   ├── logging_config.py    # RotatingFileHandler setup
│   ├── models.py            # Pydantic models (OrderRequest, OrderResponse, filters)
│   ├── orders.py            # Order placement service (orchestration layer)
│   ├── utils.py             # HMAC signing, timestamps, param redaction
│   └── validators.py        # Input validation (LOT_SIZE, PRICE_FILTER, etc.)
├── tests/
│   ├── test_client.py       # API client tests (HTTP-mocked)
│   ├── test_orders.py       # Order service tests
│   └── test_validators.py   # Validator unit tests
├── logs/                    # Generated at runtime (gitignored)
├── cli.py                   # CLI entry point (Typer + Rich)
├── .env.example             # Configuration template
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Architecture

```
CLI (cli.py)
  │  Parses args, formats output, maps exceptions to exit codes
  ▼
Order Service (bot/orders.py)
  │  Validates → builds params → calls client → parses response
  ├──▶ Validators (bot/validators.py)   — pure Decimal-based checks
  ▼
Client (bot/client.py)
  │  HMAC signing, HTTP requests, error parsing, retry logic (GET only)
  ▼
Binance Futures Testnet API
```

---

## Logging

All logs go to `logs/trading_bot.log` (rotating: 5 MB × 5 backups).

**What is logged**:
- Every outgoing API request (method, endpoint, parameters — with `signature` and API key redacted)
- Every API response (HTTP status, latency, body)
- Validation failures
- Binance error codes and messages
- Unhandled exceptions with traceback

**What is never logged**:
- API secret
- Computed signature values
- `.env` file contents

---

## Running Tests

```bash
# From the trading_bot/ directory
pytest tests/ -v
```

All tests use mocked HTTP — no API credentials or network access needed.

---

## Assumptions

1. **HTTP layer**: Direct REST calls via `requests`, not `python-binance` — gives full control over request/response logging and HMAC signing.
2. **Python version**: 3.10+ (uses `dict[str, Any]` type syntax).
3. **Scope**: Single order placement per CLI invocation. No persistent order book, position tracking, or WebSocket streaming.
4. **Account setup**: Creating the testnet account and API keys is a manual, one-time browser step.
5. **Testnet URL**: Defaults to `https://testnet.binancefuture.com`. If Binance migrates the endpoint, update `BINANCE_BASE_URL` in `.env`.
6. **No auto-retry on orders**: POST to `/fapi/v1/order` is never retried to avoid duplicate orders.

---

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `ConfigurationError: BINANCE_API_KEY is not set` | Missing `.env` file or empty key | Copy `.env.example` to `.env` and fill in credentials |
| `AuthenticationError: Binance auth error -2015` | Invalid/expired API key | Regenerate keys on the testnet dashboard |
| `Binance API error -1021: Timestamp outside recvWindow` | Clock drift between your machine and Binance | Sync your system clock; increase `RECV_WINDOW` in `.env` |
| `Binance API error -1121: Invalid symbol` | Symbol not listed on USDT-M Futures | Check available pairs on the testnet exchange |
| `NetworkError: Could not connect` | Network issue or wrong base URL | Check internet connection; verify `BINANCE_BASE_URL` in `.env` |
| `ValidationError: Quantity ... is below minimum` | Order too small for the symbol's LOT_SIZE | Increase the quantity to meet the minimum |

---

## License

This project is provided as-is for educational and evaluation purposes.
