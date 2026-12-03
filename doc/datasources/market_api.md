# Subsystem: External Market API Client

## Base URL

Configurable in `backend/config.json` under `market_api.base_url`. Default: `http://<host>:5001`

## Endpoints

### Health & Monitoring

- **GET /health**: Health check

### Symbol Data

- **GET /symbol/<tag>**: Fetch all available data for a stock symbol
- **GET /symbol/<tag>?start=<date>&end=<date>**: Same, restricted to an inclusive date window — **maximum supported span: 1 year per request**
- **GET /symbol/<tag>/<field>/**: Fetch specific field's value as JSON
- **GET /symbol/<tag>/<field>/raw**: Fetch raw field value
- **GET /symbol/historic/candle/<tag>**: Historical OHLCV data as CSV (5m candles, up to 60 days)

**Examples:**

```bash
# Health check
curl http://<host>:5001/health

# Fetch specific field (ROE)
curl http://<host>:5001/symbol/AAPL/ROE/
# Response: {"ROE": 1.7432836360316066}

# Fetch raw field value
curl http://<host>:5001/symbol/AAPL/ROE/raw
# Response: 1.7432836360316066

# Historical candles
curl http://<host>:5001/symbol/historic/candle/AAPL/raw
# Response CSV: DateTime,Close,High,Low,Open,Volume

# History restricted to a date window (inclusive; max span 1 year)
curl "http://192.168.0.102:5001/symbol/JPYEUR=X?start=2024-01-01&end=2024-06-01"
```

## Queryable Fields by Asset Type

### Stocks

| Field | Description |
|-------|-------------|
| `exDividendDate` | Ex-dividend date |
| `ROE` | Return on Equity |
| `annualGrowthRatio` | Annual growth ratio |
| `intrinsicValue` | Calculated intrinsic value |
| `discountToIntrinsicValueRatio` | Discount to intrinsic value |
| `targetRatio` | Target ratio |
| `dividendFrequency` | How often dividends are paid |
| `pegRatio` | PEG ratio |
| `peToGrowth` | P/E to growth ratio |

### ETFs

*(to be defined)*

### Currencies (Forex)

Forex pairs use the format `{CODE}{BASE}=X` (e.g. `EURUSD=X`, `JPYUSD=X`).
The `GET /symbol/{symbol}` endpoint returns OHLCV history; the `Close` field is used as the exchange rate.
History requests are chunked into consecutive windows of **at most 1 year** each (`?start=&end=`), since that is the maximum span the Market API serves per request.

**Response format:**

```json
{
  "symbol": "EURUSD=X",
  "history": {
    "2025-06-05 00:00:00+01:00": {
      "Open": 1.1422, "High": 1.1494, "Low": 1.1406,
      "Close": 1.1422, "Volume": 0
    }
  }
}
```text

| Endpoint | Used by |
|----------|---------|
| `GET /symbol/{code}{base}=X` | `POST /api/v1/currencies/sync` (manual button + daily `rate_sync` job) |

> The sync endpoint dynamically generates all unique currency pair combinations
> from the codes present in the database (format: `{CODE}{BASE}=X`). For each
> pair it fetches OHLCV history — chunked into ≤1-year windows spanning from the
> earliest transaction date (minus a 7-day buffer) to today; without any
> transactions it falls back to the provider's default recent window — and
> upserts `Close` values into the `currencies` table. Each pair result reports
> the number of windows fetched plus the covered `start`/`end` range.

**Sync response format:**

```json
{
  "synced": true,
  "pairs": [
    {"code": "EUR", "base_code": "JPY", "rates_added": 260},
    {"code": "EUR", "base_code": "USD", "rates_added": 0, "error": "Market API error: ..."},
    {"code": "JPY", "base_code": "USD", "rates_added": 260}
  ],
  "total_rates": 520,
  "warning": "Market API error for EURUSD=X: ..."
}
```text

### Commodities

*(to be defined)*

## Fundamentals Payload for the Analysis

The asset analysis uses `GET /symbol/{ticker}` once per stock. The response
includes the blocks the analysis needs:

| Block | Content |
|---|---|
| `info` | Current price, market cap, valuation ratios, growth, sector, target |
| `financials` | Annual income statement |
| `balance_sheet` | Annual balance sheet |
| `cashflow` | Annual cash-flow statement |
| `dividends` | Dividend history |

The analysis stores `info`, `financials`, `balance_sheet`, `cashflow` and
`dividends`. It drops `history` and the quarterly statements to keep the cache
small.

The provider also calculates `intrinsicValue`, `ROE`, `ROIC`, `pegRatio`,
`targetRatio` and `annualGrowthRatio`. The analysis derives the values it needs
from the cached payload. Two field sources matter:

- **PEG** — use `info.pegRatio`. The `/pegRatio/raw` endpoint returns a different
  value for the same ticker, so it is not used.
- **Risk** — `info.overallRisk` is the 1–10 governance risk (audit, board,
  compensation, shareholder rights). Lower is better.
- **Annual growth** — `annualGrowthRatio` equals the 1-year price return. The
  design uses the split-adjusted `history` close-to-close return instead of an
  extra request.

The annual statements are row-oriented JSON:

```json
{
  "Total Revenue": {
    "2025-09-30": 154000000,
    "2024-09-30": 139000000
  }
}
```

The provider usually returns four annual columns, sometimes five. The analysis
uses the last up to five and labels the range.

### Analysis sync

- One request per stock, 2 seconds apart.
- Cache in `market_fundamentals` for 7 days.
- Manual refresh only; no sync on page open.
- A single-flight lock prevents overlapping runs.
- The app's circuit breaker stops the run when the provider is unavailable.
- `fetched_at` changes only after a successful fetch.
- See `doc/plans/asset_analysis.md` for the analysis and the view.

### Screener sync

- The screener uses the same payload but stores a compact `StockAnalysis` per
  `(universe, symbol)` instead of the raw payload.
- One request per symbol, 2 seconds apart; 500 symbols ≈ 17 minutes.
- Background thread with progress; the page polls the status.
- Fresh rows (under 7 days) are skipped unless the refresh is full.
- The 1-year price return is computed from `history` before the rest is
  discarded.
- A weekly scheduler job refreshes every universe.
- See `doc/plans/screener.md`.

## Implementation Requirements

- HTTP client wrapper for all endpoints
- Response caching (fundamentals change less frequently than prices)
- Error handling for API unavailability
- Rate limiting consideration

## Resilience (retry + circuit breaker + graceful fallback)

The external API is out of our control: it can be slow, return transient 5xx /
429, or be entirely unreachable. Resilience is enforced **inside
`MarketAPIClient._request()`** (new `services/api_resilience.py`), so callers
(`routes/market.py`, `currency_svc.sync_rates`, `health.py`) keep their public
interfaces unchanged. On a confirmed outage the app keeps serving with the last
known good data — see the stale-data signal below.

### Retry — exponential backoff with jitter

Applied per request through `httpx` transport retry hooks:

| Condition | Retried? |
|---|---|
| `ConnectError`, `TimeoutException` | ✅ |
| HTTP `5xx` | ✅ |
| HTTP `429` | ✅ (honors `Retry-After` when present) |
| Other `4xx` (incl. `404`) | ❌ fails fast (`MarketAPINotFound` stays authoritative) |

Defaults: `retry_attempts=3`, base delay `0.5s`, max delay `10s`, ±20% jitter.

### Circuit breaker — per `base_url`, in-process, thread-safe

```

closed → open → half-open → closed

```

- **Closed**: normal requests. `circuit_failure_threshold` (default 5)
  consecutive failures → **open**.
- **Open**: every request fails fast with `MarketAPIUnavailable` — no 30s
  timeout stall, no retry. Lasts `circuit_cooldown_seconds` (default 60).
- **Half-open**: one trial request after the cooldown. Success → **closed**;
  failure → **open** again.

The breaker is shared across request threads and the scheduler, so a confirmed
outage is detected once and all callers fail fast together.

### Fail-fast loops

`POST /market/sync-prices` and `POST /currencies/sync` check circuit state
before fanning out. When open they return immediately with
`circuit_open: true` and per-item `skipped` entries instead of burning
`N × timeout` seconds on a dead API. The existing per-pair/per-symbol error
shape is preserved for partial failures.

### Health integration

`/api/v1/health` reports the circuit state (`closed`/`open`/`half-open`) and
`last_success_at` under `checks.market_api`-adjacent fields. The health check
must not force additional attempts against an open circuit (a healthy-but-slow
API must not slow health).

### Stale-data signal (graceful fallback to the UI)

Analytics already degrade when prices are missing:
`latest prices row → latest INVESTMENT_BUY unit_price → none` (and manual
`tracking_mode`). What is missing is **telling the user** which fallback was
used and how old the price is. Holdings responses gain per-line price metadata
on `HoldingLine`:

- `price_source`: `market-api` | `transaction-fallback` | `manual` | `none`
- `price_as_of`: ISO timestamp of the price data (or null)

The portfolio/asset pages render a callout in the same style as the income /
cash-flow rate warning (`income.exchangeRateNote` — "Exchange rates from
{date}"): e.g. *"Prices from {date} — market data unavailable"* when any
holding is `transaction-fallback`, and *"No price data"* for `none`. i18n keys
added to EN/ES. This is the same mechanism as the income-page forex
extrapolation signal, applied to asset valuation.

### Config (`backend/config.json` → `market_api.*`)

| Key | Default | Meaning |
|---|---|---|
| `retry_attempts` | `3` | Max attempts per request (transient failures only) |
| `retry_base_delay` | `0.5` | Initial backoff seconds |
| `retry_max_delay` | `10` | Backoff ceiling in seconds |
| `circuit_failure_threshold` | `5` | Consecutive failures to trip the breaker |
| `circuit_cooldown_seconds` | `60` | Open-circuit hold time before half-open |
| `sync_cron_hours` | `[0, 12]` | UTC hours the scheduled full price sync fires |
| `rate_sync_hour_utc` | `1` | UTC hour the scheduled FX rate sync fires (`null` disables it) |
| `sync_cron_pace_seconds` | `5` | Pause between symbol requests during the cron (full) sync |
| `sync_interactive_pace_seconds` | `2` | Pause between symbol requests during on-demand/auto syncs |
| `sync_freshness_hours` | `1` | Skip symbols whose last successful fetch is newer than this (interactive syncs only) |

Defaults are safe for dev; prod can tighten or loosen per observed API behavior.

## Price sync strategy

The bulk endpoint `POST /market/sync-prices` fans out over every auto-tracked
asset's `market_code` and calls `GET /symbol/{code}` per code. To avoid the
provider's throttling (which returns HTTP 500 when several symbols are requested
back-to-back), syncs are **paced** (a fixed sleep between symbols) and **avoid
redundant work** (freshness skip). There are three triggers, all sharing the
same code path via query parameters:

| Trigger | Params | Behaviour |
|---|---|---|
| **Scheduled cron** (00:00, 12:00 UTC) | `full=true, pace=5` | Full refresh — fetches every auto-tracked symbol, 5s apart. |
| **Manual "Sync Prices" button** | `full=false, pace=2, max_age_hours=1` | Incremental — skips symbols fetched < 1h ago. |
| **Auto-sync on `/market-assets` page open** | `full=false, pace=2, max_age_hours=1` | Same as the button; fire-and-forget. |

Common rules:

- `tracking_mode = manual` assets are always skipped (they have no market price).
- `last_synced_at` (per `market_assets` row) is updated **only on success**, so
  failed symbols are retried on the next run.
- **Single-flight**: an in-process guard ensures only one sync runs at a time;
  the scheduler job uses `max_instances=1` + coalesce, so cron and interactive
  syncs never overlap into a double burst.
- The circuit breaker remains the fail-fast for a confirmed outage.

## FX rate sync strategy

`POST /api/v1/currencies/sync` (also exposed as the "Sync Rates" button on the
Currencies page and a shortcut inside the Performance page rate-fallback chip)
runs `sync_rates()` over every registered currency pair:

- **Deep backfill**: history is requested from the earliest transaction date
  (minus 7 days) to today, chunked into consecutive ≤1-year windows per the
  Market API's max span. Without transactions it falls back to the provider's
  default recent window.
- **Paced**: `pace_seconds` sleep between window requests (`0.5s` interactive,
  `5s` cron).
- **Scheduled** (UC-47): APScheduler job `rate_sync` fires daily at
  `rate_sync_hour_utc` UTC — 01:00 by default, safely after the global FX close
  (~21:00–22:00 UTC), so the previous day's closing rates are captured.
  `misfire_grace_time=6h` + coalesce let an offline server catch up on boot;
  set `"rate_sync_hour_utc": null` in config to disable.
- The circuit breaker skip path is identical to price sync.

## Implementation Status

- **Implemented**: `MarketAPIClient` class in `services/api_client.py`
- **Endpoints**: `/api/v1/market/health`, `/api/v1/market/{symbol}`, `/api/v1/market/{symbol}/price`, `/api/v1/market/{symbol}/{field}`
- **Currency sync**: `POST /api/v1/currencies/sync` — dynamically generates all currency pair combinations and upserts OHLCV close values
- **Macro**: symbol `^IRX` (13-week T-bill yield) is fetched as the USA `policy_rate` proxy, stored as a macro series (`doc/datasources/macro.md`)
- **Asset analysis**: one full symbol payload per stock, cached in `market_fundamentals`, analysed on request (`doc/plans/asset_analysis.md`)
- **Tests**: Unit tests in `tests/test_market_api_client.py`
- **Required by**: Analytics Engine, Portfolio Valuation, Currency Sync, Macro pipeline
