# Plan — Asset Analysis

**Status**: implemented (BE 0.40.0 / FE 0.46.0).
**Source** (planned): `backend/services/fundamentals_sync_svc.py`,
`backend/services/analysis_svc.py`, `backend/routes/market.py`,
`frontend/src/routes/asset-analysis/+page.svelte`.
**Depends on**: `market_assets` (the watchlist), `portfolio_assets` (the held
flag), `prices` (the latest price), `currencies`, and the external Market API.

## Purpose

Give a profile one place to review the fundamentals and valuation of every stock
in the stock watchlist, whether it is held or only watched.

Per asset, the view shows:

- the current price and a fair value;
- a Buffett-style quality checklist with a score;
- five-year trends for the key business metrics;
- the data age and a manual refresh.

The universe is the watchlist, not the whole market. This keeps the external API
request count bounded and matches the rate-limit constraints of the price sync.

**Non-goals**

- No whole-market discovery or scan.
- No investment advice, recommendations or automatic orders.
- No tax, fee or portfolio-return modelling in this view.
- No ETF, fund or crypto fundamentals in v1. They are excluded from the
  analysis.
- No top picks in v1. The ranking idea is recorded as a future extension.
- No intraday analysis or price prediction.
- No extra Market API requests for calculated fields. The engine derives them
  from the one cached payload per stock.

## Glossary

| Term | Definition |
|---|---|
| **Market asset** | A ticker registered in `market_assets`. It can be held or only watched. |
| **Watchlist** | Every `STOCK` row in `market_assets`. It is the analysis universe. |
| **Held** | The profile has an open position in the asset (`net_quantity > 0`). |
| **Fundamentals** | Reported business data: revenue, profit, cash flow, balance sheet, valuation ratios. |
| **Fair value** | An estimate of the value of one share from the Graham growth formula. It is a heuristic, not a DCF. |
| **Intrinsic value** | Synonym for fair value in this view. |
| **Margin of safety** | `(fair_value − price) / fair_value`. A positive value means the price is below fair value. |
| **Discount** | The same value as the margin of safety, shown as a percentage. |
| **EPS** | Earnings per share. |
| **Earnings growth** | Year-over-year growth of earnings, as a decimal (`0.10` = 10%). |
| **ROE** | Return on equity: net income divided by shareholders' equity. |
| **ROIC** | Return on invested capital: NOPAT divided by invested capital. |
| **Debt / equity** | Total debt divided by shareholders' equity, in percent. |
| **Net margin** | Net income divided by revenue. |
| **FCF** | Free cash flow: operating cash flow minus capital expenditure. |
| **CAGR** | Compound annual growth rate over the trend window. |
| **Checklist score** | Passed criteria divided by available criteria. Unknown criteria do not count. |
| **Trend verdict** | `growing`, `stable`, `mixed`, `declining`, `improving`, `deteriorating`, `volatile` or `insufficient`. |
| **Stale** | The cached fundamentals are older than the freshness window (7 days by default). |
| **Circuit breaker** | The existing protection that fails fast when the Market API is unavailable. |

## Universe

- The list contains every `market_assets` row with `asset_type = STOCK`. The
  table is global market metadata, like prices and currencies.
- A profile-specific **Held** value comes from the open positions: an active
  portfolio asset with `net_quantity > 0`. The table no longer shows it; the
  detail modal does.
- A stock with no open position still appears as watched.
- Other types (ETF, ETC, FUND, INDEX FUND, CURRENCY, CRYPTO, OTHER) are excluded
  from the analysis. The single-asset detail endpoint can still resolve one, but
  the page does not list it.

## Data source and rate limits

The external provider exposes one endpoint that returns the full payload for a
ticker:

```text
GET /symbol/{ticker}
```

The response has these blocks:

| Block | Use |
|---|---|
| `info` | Current price, market cap, ratios, growth, sector, industry, target |
| `financials` | Annual income statement, up to five years |
| `balance_sheet` | Annual balance sheet, up to five years |
| `cashflow` | Annual cash-flow statement, up to five years |
| `dividends` | Dividend history |
| `history` | Price history; not stored by this feature |
| `quarterly_*` | Not stored by this feature |

The provider also calculates `intrinsicValue`, `ROE`, `ROIC`, `pegRatio`,
`targetRatio` and `annualGrowthRatio`. Each is a **separate** request. The
analysis does not use them. It derives the same values from the one payload, so a
refresh costs one request per stock.

### Cache

New global table `market_fundamentals`:

```sql
CREATE TABLE market_fundamentals (
    market_code TEXT PRIMARY KEY REFERENCES market_assets(market_code),
    fetched_at TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'market-api',
    payload TEXT NOT NULL
);
```

- The table is shared across profiles, like `market_assets`, `prices` and
  `currencies`.
- `payload` is JSON with `info`, `financials`, `balance_sheet`, `cashflow` and
  `dividends`. History and quarterly statements are dropped to keep the row
  small.
- The analysis is never stored. It is derived on request.
- `fetched_at` changes only after a successful fetch.
- Deleting a market asset deletes its fundamentals row. The cache never blocks
  the delete.

### Refresh strategy

- **Manual only.** The page loads the cache. It does not sync on open.
- **Bulk refresh** fetches every stock with no cache or older than
  `max_age_hours` (7 days by default).
- **Per-asset refresh** in the detail modal passes one `market_code`.
- **Full refresh** ignores freshness. It is available but not the default.
- **Pacing**: 2 seconds between requests. One request per stock.
- **Single-flight**: a process lock prevents overlapping syncs.
- **Circuit breaker**: when the Market API is open, the sync returns
  `circuit_open: true` and does not fan out.
- **Per-item errors** do not stop the run. Successful items are stored.
- The result reports `synced`, `skipped`, `errors`, `busy` and `circuit_open`.

The provider's own rate limiter is 65 requests per 120 seconds. A 2-second pace
stays well below it. A full refresh of 30 stocks takes about one minute.

## Data model

The feature adds only the cache table. It writes no transactions, schedules or
portfolio positions.

## Analysis

### Fair value

The fair value is the **Graham growth formula**, calculated from the cached
statements and `info`. It is not a Buffett formula and not a DCF.

```text
fair_value = eps * (8.5 + 2 * growth * 100)
```

- **8.5** is Graham's base P/E for a no-growth company. The **2g** term adds two
  P/E points for each 1% of expected growth.
- Graham's full formula adds a bond-yield adjustment (`× 4.4 / Y`). We use the
  simplified version because the app has no current AAA yield per currency.
- The result is a heuristic, not an industry-standard intrinsic value. The view
  labels it **Fair value (Graham estimate)**.

Inputs:

- **EPS**: `info.trailingEps` or `info.epsTrailingTwelveMonths`. If it differs
  from `price / trailingPE` by more than 25%, use the P/E-implied EPS and flag
  the mismatch. This catches a pre-split or stale EPS.
- **Growth**: the five-year net income CAGR. Fall back to the five-year EPS CAGR
  when it is positive, then to `info.earningsGrowth`.
- **No growth cap.** A genuine high growth rate produces a high fair value.
- If the growth value is greater than `2.0`, treat it as a percentage and divide
  by 100. This is a unit fix, not a cap.
- If EPS or growth is unavailable, the fair value is unavailable.
- A zero or negative growth rate is unavailable, because `8.5 + 2g` reaches zero
  at −4.25%. The detail shows the rejected value and source with a warning.
- If `fair_value / price` is above 3 or below 0.33, flag an outlier and mark the
  margin-of-safety criterion unknown. The value stays visible.
- The analyst target (`info.targetMeanPrice`) is a separate reference. It is
  never used as the fair value.
- The current price comes from the latest `prices` row. If no row exists, use
  `info.currentPrice` and mark the source as `fundamentals`.

**Worked example (8001.T, 2026-12-02)**:

- EPS 140.13, price 2,349.5, five-year net income CAGR 2.4% → fair value
  **1,862**.
- TTM EPS growth 5.4% → **2,707**.
- Latest quarter growth 32.5% → **10,300**, flagged as an outlier.
- The 5:1 split on 2025-12-29 is already reflected in the current EPS and price.

### Quality checklist

Eight fixed criteria. A criterion is `passed`, `failed` or `unknown`.
Unknown criteria do not count in the denominator.

| Key | Criterion | Pass when |
|---|---|---|
| `roe` | Return on equity | `roe >= 15%` |
| `roic` | Return on invested capital | `roic >= 12%` |
| `debt_to_equity` | Leverage | `debt_to_equity <= 50%` |
| `profit_margin` | Net margin | `profit_margin >= 10%` |
| `free_cashflow` | Cash generation | `free_cashflow > 0` |
| `growth` | Business growth | `revenue_growth > 0` and `earnings_growth > 0` |
| `margin_of_safety` | Price below fair value | `margin_of_safety >= 25%`. Unknown when the fair value is an outlier. |
| `forward_pe` | Reasonable price | `forward_pe <= 20` |

Score = passed / available. Verdict:

| Score | Verdict |
|---|---|
| `>= 75%` | Strong |
| `>= 60%` | Good |
| `>= 40%` | Fair |
| `< 40%` | Weak |
| fewer than 4 available criteria | Insufficient |

The checklist is an educational interpretation of widely published Buffett
criteria. It is not Buffett's actual method and it is not investment advice.

### Metric extraction

The annual statements are row-oriented JSON objects:

```json
{
  "Total Revenue": {
    "2025-09-30": 154000000,
    "2024-09-30": 139000000
  }
}
```

| Metric | Primary row | Fallback |
|---|---|---|
| Revenue | `Total Revenue` | `Operating Revenue` |
| Net income | `Net Income` | `Net Income Common Stockholders`, `Net Income Applicable To Common Shares` |
| Equity | `Total Stockholder Equity` | `Stockholders Equity` |
| Operating income | `Operating Income` | `info.operatingIncome` |
| Tax provision | `Tax Provision` | `info.effectiveTaxRate` |
| Pretax income | `Pretax Income` | |
| Invested capital | `Invested Capital` | `total_debt + equity − cash` |
| Operating cash flow | `Operating Cash Flow` | `info.operatingCashflow` |
| Capital expenditure | `Capital Expenditure` | |
| FCF | `Free Cash Flow` | operating cash flow minus capital expenditure |

- `debt_to_equity` comes from `info.debtToEquity` (a percentage) or
  total debt divided by equity.
- `profit_margin` comes from `info.profitMargins` (a decimal).
- `revenue_growth` and `earnings_growth` come from `info`.
- `dividend_yield` is the trailing 12-month dividends divided by the price.
  This avoids the unit ambiguity of `info.dividendYield`.
- `payout_ratio` comes from `info.payoutRatio`, fallback TTM dividends divided by
  EPS.
- `beta`, `market_cap`, the 52-week range, `target_mean_price` and
  `recommendation_key` come from `info`.

### Five-year trends

Five metrics. FCF is mandatory.

| Metric | Calculation |
|---|---|
| Revenue | Annual revenue |
| Net income | Annual net income |
| Free cash flow | FCF as above |
| Net margin | Net income / revenue per year |
| ROE | Net income / ending equity per year |

- Use the last up to five annual columns, sorted ascending. The provider usually
  returns four. The view labels the range, for example *FY2022–FY2025 (4 years)*.
- Fewer than three usable years gives `insufficient`.

**Verdicts**

For revenue, net income and FCF:

```text
cagr = (last / first)^(1 / (n - 1)) - 1
```

- `growing`: CAGR >= +5%.
- `declining`: CAGR <= -5%.
- `stable`: between the two.
- `volatile`: the series changes sign, or has at least two rises and two falls
  (a choppy series).

For net margin and ROE:

```text
change_pp = last_pp - first_pp
```

- `improving`: >= +2 pp.
- `deteriorating`: <= -2 pp.
- `stable`: between the two.
- `volatile`: at least two rises and two falls (a choppy series).

**Overall business trend**:

- `growing`: revenue, net income and FCF all grow.
- `stable`: revenue, net income and FCF are stable, and margins and ROE are
  stable or improving.
- `deteriorating`: revenue, net income or FCF declines, or margins or ROE
  deteriorate.
- `mixed`: the signals disagree.
- `insufficient`: fewer than three usable years for the core metrics.

**Worked example**:

| Metric | FY21 | FY22 | FY23 | FY24 | FY25 | Change | Verdict |
|---|---|---|---|---|---|---|---|
| Revenue | 100 | 112 | 126 | 139 | 154 | +11.4% CAGR | Growing |
| Net income | 12 | 14 | 15 | 18 | 21 | +15.0% CAGR | Growing |
| Free cash flow | 9 | 11 | 12 | 15 | 18 | +18.9% CAGR | Growing |
| Net margin | 12.0% | 12.5% | 11.9% | 12.9% | 13.6% | +1.6 pp | Stable |
| ROE | 18.0% | 19.0% | 18.5% | 20.0% | 21.0% | +3.0 pp | Improving |

The overall trend is `growing`.

### Currency

The per-share price and fair value stay in the **asset's native currency**. The
fair-value formula uses EPS in that currency. Converting the price without
converting EPS would make the comparison wrong. The table and the detail show the
currency code. The page does not apply the global display currency to these
values.

The environmental totals such as market cap and FCF are also native-currency
amounts and carry the same code.

## API

All routes are profile-scoped (`X-Profile-ID`).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/market/analysis` | List every market asset with the summary analysis |
| `GET` | `/market/analysis/{market_code}` | Full analysis for one asset |
| `POST` | `/market/sync-fundamentals` | Refresh the fundamentals cache |

The analysis routes are declared **before** `GET /market/{symbol}`. Otherwise the
symbol route captures `analysis`.

### List response

```json
{
  "as_of": "2026-12-02T13:00:00",
  "counts": {
    "total": 12,
    "stocks": 9,
    "analysed": 7,
    "stale": 2
  },
  "items": [
    {
      "market_code": "AAPL",
      "ticker": "AAPL",
      "name": "Apple Inc.",
      "asset_type": "STOCK",
      "asset_class": "VI",
      "currency": "USD",
      "held": true,
      "price": 250.0,
      "price_as_of": "2026-12-02",
      "price_source": "market-api",
      "has_fundamentals": true,
      "fetched_at": "2026-12-01T13:00:00",
      "stale": false,
      "fair_value": 280.0,
      "margin_of_safety_pct": 10.7,
      "pe": 30.0,
      "roe_pct": 150.0,
      "checklist_score": 6,
      "checklist_max": 8,
      "checklist_verdict": "good",
      "trend": "growing"
    }
  ]
}
```

### Detail response

The detail adds:

- company facts (`sector`, `industry`, `long_name`);
- the full fundamentals grid;
- the fair-value inputs (`eps`, `growth`, `growth_raw`, `eps_source`,
  `growth_source`) and the `fair_value_warnings` array;
- the criteria array with value, threshold, pass/fail/unknown and a label key;
- the trends object:

```json
{
  "years": ["2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"],
  "metrics": {
    "revenue": {"values": [100, 112, 126, 139], "change_pct": 11.6, "verdict": "growing"},
    "net_income": {"values": [12, 14, 15, 18], "change_pct": 14.5, "verdict": "growing"},
    "free_cashflow": {"values": [9, 11, 12, 15], "change_pct": 18.6, "verdict": "growing"},
    "net_margin": {"values": [12.0, 12.5, 11.9, 12.9], "change_pp": 0.9, "verdict": "stable"},
    "roe": {"values": [18.0, 19.0, 18.5, 20.0], "change_pp": 2.0, "verdict": "improving"}
  },
  "overall": "growing"
}
```

### Sync response

```json
{
  "synced": 3,
  "skipped": 5,
  "errors": [{"market_code": "XYZ", "error": "Market API error: ..."}],
  "busy": false,
  "circuit_open": false
}
```

## View

One page, `/asset-analysis`, under **Investments**.

```text
Asset Analysis                               [Refresh fundamentals]  Native currencies

[ Stocks 12 ] [ Analysed 9 ] [ Below fair value 4 ] [ Avg score 5.4/8 ]

Ticker / Name      Price   Fair value  Margin  P/E  ROE   Score  Trend    Verdict
AAPL Apple Inc.    250.00  280.00      +10.7%  30   150%  5/8    Growing  Good
...
```

- Summary cards are unitless counts or ratios. The first card counts stocks.
- There is no filter bar.
- The table is sortable. Default sort is checklist score descending, then margin
  of safety.
- Row click opens the detail modal:
  - company facts and the price/fair-value summary;
  - fundamentals grid;
  - fair-value card labelled **Graham estimate**, with EPS, growth, the input
    sources, the raw growth and warnings;
  - eight-criterion checklist;
  - five-year trends table with sparklines;
  - fetch date, price source and a per-asset refresh.
- Stocks without fundamentals show *Not fetched*.
- A warning marker appears on the fair value cell when the inputs are flagged.
- Privacy mode masks monetary values. Ratios, percentages and trend sparklines
  stay visible.
- Stale badge when `fetched_at` is older than 7 days.
- API outage: cached data stays visible with a warning. The refresh reports the
  circuit state.
- Empty state when the watchlist has no stocks, with a link to Market Assets.

## Top picks (deferred)

The first version does not choose a top pick. The table default order is the
simple best-first view.

A later version can add a top section. It can combine the checklist score, the
margin of safety and the trend verdict, with a diversification rule. A ranking
model or ML is optional and is not part of this plan.

## Edge cases

| Case | Behaviour |
|---|---|
| No stock assets | Empty state with a link to Market Assets. |
| No fundamentals for a stock | *Not fetched*; the refresh fetches it. |
| Fundamentals older than 7 days | *Stale* badge; the cache stays visible. |
| Market API circuit open | Warning; cached data stays; refresh returns `circuit_open`. |
| Non-stock asset | Excluded from the list. The detail endpoint still resolves it. |
| No stored price | Use `info.currentPrice`; mark the source. |
| No price at all | Price and margin show *—*. |
| EPS or growth not positive | Fair value unavailable; the checklist marks the margin criterion unknown. |
| Missing statement rows | The affected metric is unknown and excluded from the trend. |
| Fewer than three years | Trend verdict `insufficient`. |
| Privacy mode | Amounts masked; ratios and percentages visible. |
| Display currency | Not applied to the analysis values; the asset currency is shown. |
| Profile switch | The watchlist is global; the detail Held value follows the profile. |

## Test plan

**Backend**

- Fair value and discount for a known EPS, growth and price.
- Fair value unavailable for non-positive EPS or growth.
- Checklist passes, fails, unknown exclusion, score and verdict thresholds.
- Trend extraction for revenue, net income, FCF, net margin and ROE.
- Trend verdicts: growing, stable, mixed, declining, volatile, insufficient.
- Fair value: five-year CAGR preference, no growth cap, percentage
  normalization, EPS/P-E mismatch and outlier warning.
- Overall trend: growing, stable, mixed, deteriorating, insufficient.
- The list excludes non-stock market assets.
- Sync: one request per stock, freshness skip, pacing call, per-item error,
  circuit open, single-flight busy.
- Routes: list, detail, sync, 404 for an unknown market code.
- Migration: table and verify.
- Market asset delete removes the cache row.

**Frontend**

- Page loads stock items and summary counts.
- No filter bar, and no Type or Held columns.
- Mixed trend shows the localized label and badge.
- Fair value card shows the Graham label, sources and warnings.
- Sort by score and margin.
- Detail modal renders fundamentals, fair value, checklist and trends.
- Sparkline renders for each trend metric.
- Refresh calls the sync endpoint and reloads.
- Stale, empty, error and privacy states.
- i18n keys in EN, ES and JA.

**E2E**

- `/asset-analysis` loads and shows the page title.

## Delivery

1. Docs: this plan, UC-64 to UC-66, the view spec, calculation §19 and the index
   updates.
2. Backend: migration, sync service, analysis service, routes and tests.
3. Frontend: page, table, detail modal, trends, sparkline, i18n and tests.
4. Versions: BE `0.39.2`, FE `0.45.2`. One changelog entry per service.

## Decisions log

1. **Universe is the stock watchlist.** Every `STOCK` market asset, held or
   watched. The Held value is profile-specific and appears in the detail.
2. **Stocks only are listed.** Other asset types are excluded from the analysis.
3. **One request per stock.** The analysis is derived from the cached full
   payload. The provider's per-field calculated values are not fetched.
4. **Manual refresh with a 7-day cache.** No auto-sync on page open. 2-second
   pacing, single-flight and the circuit breaker.
5. **Graham heuristic, not a DCF.** EPS times `(8.5 + 2 × growth × 100)`, with
   a five-year CAGR input, no cap, unit normalization, an EPS/P-E cross-check and
   an outlier warning. The analyst target is separate.
6. **Eight fixed checklist criteria.** Unknown criteria do not count. The result
   is educational, not investment advice.
7. **Five trend metrics.** Revenue, net income, FCF, net margin and ROE. Up to
   five annual years, usually four.
8. **Native currency.** No display-currency conversion for per-share values or
   fundamentals.
9. **Top picks deferred.** The first version sorts by score and margin.
10. **Sidebar under Investments.** The analysis sits with Portfolio Assets,
    Dividends, Performance and Strategy.

11. **Split-aware per-share valuation.** The fair value cross-checks
    `trailingEps` with `price / trailingPE` and prefers the P/E-implied EPS when
    they disagree. The five-year trends are not per-share, so the 5:1 split on
    8001.T does not distort them. Any future per-share trend must be
    split-adjusted.

## Split-aware per-share valuation

The current five-year trends are revenue, net income, FCF, net margin and ROE.
None are per-share, so the 5:1 split on 8001.T does not distort them.

The fair value uses the current trailing EPS and cross-checks it against
`price / trailingPE`. If the two differ by more than 25%, the P/E-implied EPS is
used and the detail shows a warning. This catches a pre-split or stale EPS.

The remaining future work is per-share history: if the analysis adds EPS or
dividend-per-share trends, adjust them for splits. 8001.T is the reference
example.
