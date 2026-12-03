# Tier 11 — Asset Analysis

Fundamentals and valuation for the stock watchlist. The universe is every
`market_assets` row with `asset_type = STOCK`, held or watched. The analysis is read-only; the only
stored data is the fundamentals cache.

All use cases are implemented (BE 0.39.0 / FE 0.45.0). See `doc/plans/asset_analysis.md` for the full design
and `doc/calculations/finance.md` §19 for the formulas.

> **Currency note**: per-share prices, fair values and fundamentals stay in the
> asset's native currency. The analysis does not apply the global display
> currency.

---

## UC-64: View asset analysis

**Status**: ✅ implemented (BE 0.40.0 / FE 0.46.0).

**Trigger**: The user opens `/asset-analysis`, or changes the sort.

**Modeling decision**:

- The list contains every `market_assets` row with `asset_type = STOCK`, not only
  held positions. The Held value is profile-specific, comes from open positions
  (`net_quantity > 0`) and appears in the detail.
- Other asset types are excluded from the analysis. The single-asset detail
  endpoint can still resolve one.
- The response is derived on request from the cached fundamentals. Nothing is
  written.
- The latest price comes from `prices`; `info.currentPrice` is a fallback.
- The default order is checklist score descending, then margin of safety.
- The screen does not convert amounts to the display currency.

**Inputs**: the profile and the sort.

**Outputs**: the summary counts and the stock items (price, fair value, margin,
ratios, checklist score, trend and verdict).

**Formula**: `doc/calculations/finance.md` §19.

**Entities affected**: `market_assets`, `portfolio_assets`, `prices` and
`market_fundamentals` (read only).

**API**: `GET /market/analysis`.

**UI pages**: `/asset-analysis` under Investments.

**See**: `doc/plans/asset_analysis.md`, `doc/subsystems/views/asset_analysis.md`.

---

## UC-65: Refresh market fundamentals

**Status**: ✅ implemented (BE 0.40.0 / FE 0.46.0).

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

**API**:

- `POST /market/sync-fundamentals?full=false&pace=2&max_age_hours=168`
- `POST /market/sync-fundamentals?market_code=AAPL`

**UI pages**: `/asset-analysis` — page refresh and per-asset refresh.

**See**: `doc/plans/asset_analysis.md`, `doc/datasources/market_api.md`.

---

## UC-66: Assess a stock

**Status**: ✅ implemented (BE 0.40.0 / FE 0.46.0).

**Trigger**: The user opens an asset row in the analysis.

**Modeling decision**:

- The detail is derived from the cached payload. It writes nothing.
- **Fair value**: the Graham growth formula `EPS × (8.5 + 2 × growth × 100)`.
  The growth input is the five-year net income CAGR, with the five-year EPS CAGR
  and `earningsGrowth` as fallbacks. There is no growth cap. A growth value above
  `2.0` is treated as a percentage and divided by 100. EPS is cross-checked
  against `price / trailingPE`; the P/E-implied EPS wins when they differ by more
  than 25%. A zero or negative growth rate keeps the value unavailable; the
  detail shows the rejected value and source with a warning. An outlier
  `fair_value / price` above 3 or below 0.33 is flagged and the margin-of-safety
  criterion becomes unknown. The value stays visible. The view labels it
  **Fair value (Graham estimate)**, not a DCF. The analyst target is shown
  separately, never as fair value.
- **Checklist**: eight fixed criteria. Unknown criteria are excluded from the
  score. The verdict is Strong, Good, Fair, Weak or Insufficient. The checklist
  is educational, not investment advice.
- **Trends**: revenue, net income, free cash flow, net margin and ROE over the
  last up to five annual years. The provider usually returns four. Fewer than
  three usable years gives `insufficient`.
- The trend verdicts are `growing`, `stable`, `declining`, `improving`,
  `deteriorating`, `volatile` or `insufficient`. The overall trend can also be
  `mixed`.
- The overall business trend combines the five metrics.
- The fair value cross-checks EPS against `price / trailingPE`, which catches a
  pre-split or stale EPS. The five-year trends are not per-share, so the 5:1
  split on 8001.T does not distort them. Any future per-share trend must be
  split-adjusted.
- Monetary values are native-currency and are masked in privacy mode.
  Percentages stay visible.

**Inputs**: `market_code`.

**Outputs**: company facts, the fundamentals grid, fair-value inputs, the
criteria array and the trends object.

**Formula**: `doc/calculations/finance.md` §19.

**Entities affected**: `market_fundamentals`, `prices` and `market_assets` (read
only).

**API**: `GET /market/analysis/{market_code}`.

**UI pages**: `/asset-analysis` — detail modal.

**See**: `doc/plans/asset_analysis.md`, `doc/subsystems/views/asset_analysis.md`,
`doc/calculations/finance.md` §19.
