# Kalshi Weather Trading Bot — Detailed Implementation Plan

## Context

Build a Python bot that trades Kalshi weather (high temperature) contracts. The user provides daily weather forecasts per city via `.env`. The bot buys **YES** on the matching temperature bracket and **NO** on brackets that are 2+ degrees away from the forecast. It runs on a configurable schedule (default: once/day) and supports dry-run mode.

### Research Sources
- [Kalshi API Auth Docs](https://docs.kalshi.com/getting_started/quick_start_authenticated_requests)
- [Kalshi Markets API](https://docs.kalshi.com/api-reference/market/get-markets)
- [Kalshi Order API](https://docs.kalshi.com/getting_started/quick_start_create_order)
- [Kalshi Weather Markets](https://kalshi.com/category/climate/daily-temperature)
- [KXHIGH Weather Bot Reference](https://github.com/suislanchez/polymarket-kalshi-weather-bot)
- [Kalshi Python SDK](https://pypi.org/project/kalshi-python/2.1.0/)

---

## Architecture Overview

```
Kalshi_Weather2/
├── main.py                 # Entry point — scheduler + orchestration
├── config.py               # Load & validate .env configuration
├── kalshi_client.py        # Authenticated Kalshi API client (RSA-PSS)
├── market_discovery.py     # Fetch & parse KXHIGH weather markets
├── trading_logic.py        # YES/NO decision engine
├── logger_setup.py         # Structured logging config
├── .env.example            # Template with all config vars
├── .env                    # User's actual config (gitignored)
├── requirements.txt        # Dependencies
└── .gitignore
```

---

## Step 1: Project Config & Environment (`.env`)

### `.env` structure:

```env
# === Kalshi Credentials ===
KALSHI_API_KEY_ID=your-api-key-id
KALSHI_PRIVATE_KEY_PATH=./kalshi_private_key.pem

# === Cities & Weather ===
# Comma-separated city codes matching Kalshi KXHIGH tickers
# Available: NY, CHI, MIA, LAX, DEN, AUS, ATL, etc.
# Remove a city from this list to stop trading it
CITIES=NY,CHI,MIA,LAX,DEN

# Daily weather forecasts per city (high temp in °F)
WEATHER_NY=72
WEATHER_CHI=65
WEATHER_MIA=85
WEATHER_LAX=74
WEATHER_DEN=58

# === Trading Parameters ===
# Number of YES contracts to buy per city
YES_CONTRACTS_NY=5
YES_CONTRACTS_CHI=5
YES_CONTRACTS_MIA=5
YES_CONTRACTS_LAX=5
YES_CONTRACTS_DEN=5

# Number of NO contracts to buy per city
NO_CONTRACTS_NY=5
NO_CONTRACTS_CHI=5
NO_CONTRACTS_MIA=5
NO_CONTRACTS_LAX=5
NO_CONTRACTS_DEN=5

# Max price (in cents, 1-99) to pay for a contract
BUY_CAP=30

# === Execution ===
# How many times to run in a 24-hour period (1 = once/day, 12 = every 2h)
RUN_FREQUENCY=1

# Set to true to simulate trades without placing real orders
DRY_RUN=true
```

### `config.py` — loads and validates all env vars:
- Uses `python-dotenv` to load `.env`
- Parses `CITIES` into a list, dynamically reads `WEATHER_<CITY>`, `YES_CONTRACTS_<CITY>`, `NO_CONTRACTS_<CITY>`
- Validates all required fields exist and are valid
- If a city is removed from `CITIES`, its weather/contract vars are simply ignored — no errors

---

## Step 2: Kalshi API Client (`kalshi_client.py`)

### Authentication (RSA-PSS):
- **Base URL**: `https://trading-api.kalshi.com/trade-api/v2`
- **Headers**: `KALSHI-ACCESS-KEY`, `KALSHI-ACCESS-TIMESTAMP`, `KALSHI-ACCESS-SIGNATURE`
- **Signing**: RSA-PSS with SHA-256 — sign `timestamp + method + path` with private key PEM file
- Each request is independently signed (no session tokens/JWT needed)

### Key Methods:
| Method | Endpoint | Purpose |
|--------|----------|---------|
| `get_markets(series_ticker, status)` | `GET /markets?series_ticker=KXHIGH{city}&status=open` | Fetch open weather markets for a city |
| `get_event(event_ticker)` | `GET /events/{event_ticker}` | Get event details with all market tickers |
| `get_market(ticker)` | `GET /markets/{ticker}` | Get a single market's orderbook/prices |
| `place_order(ticker, side, count, price)` | `POST /portfolio/orders` | Place a buy order (yes or no) |
| `get_positions()` | `GET /portfolio/positions` | Check existing positions to avoid duplicates |
| `get_balance()` | `GET /portfolio/balance` | Check account balance before trading |

### Order payload example:
```json
{
  "ticker": "KXHIGHNY-26APR14-T52",
  "action": "buy",
  "side": "yes",
  "count": 5,
  "type": "limit",
  "yes_price": 28
}
```

### Error handling:
- Retry on 429 (rate limit) with exponential backoff
- Log and skip on 400 (bad request) or 403 (insufficient funds)
- Raise on 401 (auth failure) — indicates bad key config

---

## Step 3: Market Discovery (`market_discovery.py`)

### How KXHIGH markets are structured:
- **Series ticker**: `KXHIGH{CITY}` (e.g., `KXHIGHNY`, `KXHIGHCHI`)
- **Event ticker**: `KXHIGH{CITY}-{DATE}` (e.g., `KXHIGHNY-26APR14`)
- **Market ticker**: `KXHIGH{CITY}-{DATE}-T{TEMP}` (e.g., `KXHIGHNY-26APR14-T52`)
- Each event has ~6 brackets: 2 edge brackets (everything under/over) + 4 middle brackets (2°F wide each)
- Settlement based on NWS (National Weather Service) final climate report

### Discovery flow:
1. For each city in `CITIES`, call `GET /markets?series_ticker=KXHIGH{city}&status=open`
2. Filter to today's event (match date in ticker)
3. Parse each market ticker to extract the temperature threshold
4. Use the market response data to determine the bracket range (each bracket covers 2°F)
5. Fetch current yes/no prices for each bracket
6. Return structured data per city:
   ```python
   {
     "city": "NY",
     "event_ticker": "KXHIGHNY-26APR14",
     "brackets": [
       {"ticker": "KXHIGHNY-26APR14-T48", "range": (48, 49), "yes_price": 5, "no_price": 95},
       {"ticker": "KXHIGHNY-26APR14-T50", "range": (50, 51), "yes_price": 12, "no_price": 88},
       {"ticker": "KXHIGHNY-26APR14-T52", "range": (52, 53), "yes_price": 28, "no_price": 72},
       {"ticker": "KXHIGHNY-26APR14-T54", "range": (54, 55), "yes_price": 35, "no_price": 65},
       {"ticker": "KXHIGHNY-26APR14-T56", "range": (56, 57), "yes_price": 15, "no_price": 85},
       {"ticker": "KXHIGHNY-26APR14-T58", "range": (58, 100), "yes_price": 5, "no_price": 95},
     ]
   }
   ```

---

## Step 4: Trading Logic (`trading_logic.py`)

### Core algorithm per city:

```
Given: forecast_temp, brackets[], buy_cap, yes_count, no_count

1. FIND THE YES BRACKET:
   → The bracket whose temperature range contains forecast_temp
   → If yes_price <= buy_cap → BUY YES (yes_count contracts)
   → If yes_price > buy_cap → LOG WARNING, skip

2. FIND THE NO BRACKETS:
   → For each bracket that does NOT contain forecast_temp:
     → Calculate distance = min distance from forecast_temp to bracket range
     → If distance >= 2 → candidate for NO buy
       → If no_price <= buy_cap → BUY NO (no_count contracts)
       → If no_price > buy_cap → LOG WARNING, skip
     → If distance < 2 → TOO CLOSE, skip (log info)
```

### Worked example:
```
forecast = 56
brackets: [≤52, 53-54, 55-56, 57-58, ≥59]

→ 55-56 contains 56       → BUY YES ✓
→ 57-58: closest edge=57, distance from 56 = 1  → TOO CLOSE, skip
→ 53-54: closest edge=54, distance from 56 = 2  → BUY NO ✓
→ ≤52:   closest edge=52, distance from 56 = 4  → BUY NO ✓
→ ≥59:   closest edge=59, distance from 56 = 3  → BUY NO ✓
```

### Safety checks before every trade:
- Check existing positions → avoid duplicate orders on same bracket
- Verify account balance is sufficient for the order
- Enforce `BUY_CAP` strictly — never pay more than this per contract
- In `DRY_RUN=true` mode: log exactly what would be bought but skip the API call

---

## Step 5: Scheduler & Entry Point (`main.py`)

### Execution modes based on `RUN_FREQUENCY`:
| Value | Behavior | Interval |
|-------|----------|----------|
| 1 | Run once and exit (cron-friendly) | — |
| 2 | Loop, run every 12 hours | 12h |
| 4 | Loop, run every 6 hours | 6h |
| 12 | Loop, run every 2 hours | 2h |
| 24 | Loop, run every 1 hour | 1h |

### Main loop pseudocode:
```python
def run_trading_cycle():
    config = load_config()
    client = KalshiClient(config)

    for city in config.cities:
        markets = discover_markets(client, city)
        forecast = config.get_weather(city)
        decisions = evaluate_trades(markets, forecast, config)
        execute_trades(client, decisions, config.dry_run)

if config.run_frequency == 1:
    run_trading_cycle()
else:
    interval_hours = 24 / config.run_frequency
    schedule.every(interval_hours).hours.do(run_trading_cycle)
    run_trading_cycle()  # run immediately on start
    while True:
        schedule.run_pending()
        time.sleep(60)
```

---

## Step 6: Logging (`logger_setup.py`)

### Outputs:
- **Console**: colored, human-readable
- **File**: `trading.log` with daily rotation

### Log events:
| Event | Level | Example |
|-------|-------|---------|
| Trade placed | INFO | `BUY YES 5x KXHIGHNY-26APR14-T72 @ 28¢` |
| Trade skipped (cap) | WARNING | `SKIP KXHIGHNY-26APR14-T48 YES @ 45¢ exceeds cap 30¢` |
| Trade skipped (close) | INFO | `SKIP NO KXHIGHNY-26APR14-T74: distance 1°F < 2°F threshold` |
| Dry run | INFO | `[DRY RUN] Would BUY NO 5x KXHIGHNY-26APR14-T48 @ 8¢` |
| API error | ERROR | `Kalshi API error 429: rate limited, retrying in 5s` |
| Cycle complete | INFO | `Trading cycle complete: 3 YES, 8 NO across 5 cities` |
| Config loaded | INFO | `Loaded config: 5 cities, cap=30¢, freq=1, dry_run=true` |

---

## Step 7: Dependencies

### `requirements.txt`:
```
requests>=2.31.0
python-dotenv>=1.0.0
cryptography>=41.0.0
schedule>=1.2.0
```

---

## Verification & Testing Plan

| Test | How | Expected |
|------|-----|----------|
| Config validation | Remove a required env var, run | Clear error message |
| City removal | Remove a city from CITIES list | Bot ignores that city entirely |
| Dry run | `DRY_RUN=true`, run | Logs show decisions, no orders placed |
| Single city | `CITIES=NY` only | Only NY markets fetched and traded |
| Buy cap enforcement | Set `BUY_CAP=1` | All trades skipped with warnings |
| Distance logic | Set weather to edge of bracket | Correct YES/NO decisions per algorithm |
| Live single trade | `DRY_RUN=false`, 1 contract, 1 city | Order appears on Kalshi dashboard |
| Scheduler | `RUN_FREQUENCY=2` | Runs twice with correct interval |

---

## Implementation Order

1. **`config.py`** + **`.env.example`** — foundation, everything depends on config
2. **`kalshi_client.py`** — API auth (RSA-PSS) + all endpoints
3. **`market_discovery.py`** — fetch and parse KXHIGH weather markets
4. **`trading_logic.py`** — YES/NO decision engine with distance calculation
5. **`logger_setup.py`** — structured logging to console + file
6. **`main.py`** — orchestration + scheduler
7. **End-to-end dry run test** — verify full pipeline works
