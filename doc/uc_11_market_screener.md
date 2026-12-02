# Tier 11 — Market Screener

Fundamentals and valuation for the market-asset watchlist. The universe is every
row in `market_assets`, held or watched. The analysis is read-only; the only
stored data is the fundamentals cache.

All use cases are implemented (BE 0.39.0 / FE 0.45.0). See `doc/plans/market_screener.md` for the full design
and `doc/calculations/finance.md` §19 for the formulas.

> **Currency note**: per-share prices, fair values and fundamentals stay in the
> asset's native currency. The screener does not apply the global display
> currency.

---

## UC-64: View market screener

**Status**: ✅ implemented (BE 0.39.0 / FE 0.45.0).

**Trigger**: The user opens `/screener`, or changes a filter or sort.

**Modeling decision**:

- The list contains every `market_assets` row, not only held positions. The Held
  badge is profile-specific and comes from open positions (`net_quantity > 0`).
- Stocks are analysed. Other asset types are listed as *Not analysed*.
- The response is derived on request from the cached fundamentals. Nothing is
  written.
- The latest price comes from `prices`; `info.currentPrice` is a fallback.
- The default order is checklist score descending, then margin of safety.
- The screen does not convert amounts to the display currency.

**Inputs**: the profile, the filters and the sort.

**Outputs**: the summary counts and the list items (price, fair value, margin,
ratios, checklist score, trend and verdict).

**Formula**: `doc/calculations/finance.md` §19.

**Entities affected**: `market_assets`, `portfolio_assets`, `prices` and
`market_fundamentals` (read only).

**API** (planned): `GET /market/screener`.

**UI pages** (planned): `/screener` under Investments.

**See**: `doc/plans/market_screener.md`, `doc/subsystems/views/screener.md`.

---

## UC-65: Refresh market fundamentals

**Status**: ✅ implemented (BE 0.39.0 / FE 0.45.0).

**Trigger**: The user clicks *Refresh fundamentals* on the page, or refreshes one
asset in the detail modal.

**Modeling decision**:

- One `GET /symbol/{ticker}` request per stock. The payload includes `info`,
  `financials`, `balance_sheet`, `cashflow` and `dividends`; history and
  quarterly statements are dropped.
- The response is stored in the global `market_fundamentals` cache. The cache is
  shared across profiles.
- The bulk refresh skips stocks with a cache newer than 7 days. A full refresh
  ignores freshness. A per-asset refresh passes one `market_code`.
- Requests are paced 2 seconds apart. A single-flight lock prevents overlap. The
  circuit breaker stops the run when the Market API is unavailable.
- `fetched_at` changes only on success. A failed item stays stale and is retried
  on the next refresh.
- The analysis is never stored. It is derived from the payload.

**Inputs**: `full`, `pace`, `max_age_hours`, optional `market_code`.

**Outputs**: `synced`, `skipped`, `errors`, `busy` and `circuit_open`.

**Entities affected**: `market_fundamentals` (write), `market_assets` (read).

**API** (planned):

- `POST /market/sync-fundamentals?full=false&pace=2&max_age_hours=168`
- `POST /market/sync-fundamentals?market_code=AAPL`

**UI pages** (planned): `/screener` — page refresh and per-asset refresh.

**See**: `doc/plans/market_screener.md`, `doc/datasources/market_api.md`.

---

## UC-66: Assess a stock

**Status**: ✅ implemented (BE 0.39.0 / FE 0.45.0).

**Trigger**: The user opens an asset row in the screener.

**Modeling decision**:

- The detail is derived from the cached payload. It writes nothing.
- **Fair value**: `EPS × (8.5 + 2 × earnings growth × 100)`. The discount and the
  margin of safety follow from the current price. The analyst target is shown
  separately, never as fair value.
- **Checklist**: eight fixed criteria. Unknown criteria are excluded from the
  score. The verdict is Strong, Good, Fair, Weak or Insufficient. The checklist
  is educational, not investment advice.
- **Trends**: revenue, net income, free cash flow, net margin and ROE over the
  last up to five annual years. The provider usually returns four. Fewer than
  three usable years gives `insufficient`.
- The trend verdicts are `growing`, `stable`, `declining`, `improving`,
  `deteriorating`, `volatile` or `insufficient`.
- The overall business trend combines the five metrics.
- Monetary values are native-currency and are masked in privacy mode.
  Percentages stay visible.

**Inputs**: `market_code`.

**Outputs**: company facts, the fundamentals grid, fair-value inputs, the
criteria array and the trends object.

**Formula**: `doc/calculations/finance.md` §19.

**Entities affected**: `market_fundamentals`, `prices` and `market_assets` (read
only).

**API** (planned): `GET /market/screener/{market_code}`.

**UI pages** (planned): `/screener` — detail modal.

**See**: `doc/plans/market_screener.md`, `doc/subsystems/views/screener.md`,
`doc/calculations/finance.md` §19.
