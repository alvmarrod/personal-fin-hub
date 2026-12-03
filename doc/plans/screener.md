# Plan — Screener

**Status**: implemented (BE 0.42.0 / FE 0.49.0).
**Source**: `backend/services/screener_svc.py`, `backend/routes/screener.py`,
`frontend/src/routes/screener/+page.svelte`,
`frontend/src/lib/utils/screening.js`.
**Depends on**: the external Market API and the analysis engine in
`services/analysis_svc.py`.

## Purpose

The screener is an exploratory view of a **broad, user-imported list** (for
example, the S&P 500). It is not the watchlist. The distinction:

| View | List | Purpose |
|---|---|---|
| Asset Analysis (`/asset-analysis`) | The stock watchlist (`market_assets`) | Deep dive on a curated list |
| Screener (`/screener`) | Imported ticker lists | Filter and rank many stocks |

The watchlist is not polluted with index members. The screener has its own
tables and its own sync.

## List

- The user creates a named list and adds tickers: one per line, or comma-separated.
- Lines starting with `#` are comments. Duplicates are removed.
- Multiple lists (`S&P 500`, `TOPIX`, `My 100`) share the same tables.
- The management modal creates, renames and deletes lists; it adds and removes tickers. There is no whole-list replace.
- The provider has no index-constituent endpoint. The imported list is the
  source of membership; that stays outside the provider, as the asset-evaluation
  HLD already notes.

## Data source and rate limits

The screener uses the same `GET /symbol/{ticker}` payload as the asset analysis.

- One request per symbol, 2 seconds apart.
- 500 symbols ≈ 17 minutes for the first sync. This runs in a background thread,
  never inside the request that starts it.
- Cache freshness: 7 days. A refresh skips fresh rows unless `full=true`.
- A single-flight guard prevents two syncs of the same list.
- Per-symbol failures do not stop the run; the old row is kept.
- The existing circuit breaker stops the run when the provider is unavailable.
- A weekly scheduler job refreshes every list (`screener.sync_weekday`,
  `screener.sync_hour_utc`).

## Storage

Migrations `037_screener_universe` and `038_screener_lists` add the list
tables:

```sql
CREATE TABLE screener_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE screener_symbols (
    list_id INTEGER NOT NULL REFERENCES screener_lists(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    fetched_at TEXT,
    analysis TEXT,
    PRIMARY KEY (list_id, symbol)
);

CREATE TABLE screener_sync (
    list_id INTEGER PRIMARY KEY REFERENCES screener_lists(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'idle',
    total INTEGER NOT NULL DEFAULT 0,
    done INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    finished_at TEXT,
    message TEXT
);
```

`038_screener_lists` converts existing name-keyed universes into list rows,
re-links their symbols and sync state, and preserves the cached analyses.

- `analysis` is the compact `StockAnalysis` JSON (about 5 KB per symbol). 500
  symbols are about 2.5 MB.
- The sync reuses `analysis_svc.analyse_symbol`, so the screener and the
  watchlist apply the same formulas.
- `price_growth_1y_pct` is computed from the payload `history` before the rest
  is discarded. The series is split-adjusted; the base point is the close
  closest to one year before the last point.
- The price is the payload price at sync time. There is no live price for a
  500-symbol list.

## Fields

| Group | Column | Source |
|---|---|---|
| Market | Stock price 1y | `history` close-to-close, split-adjusted |
| Market | Price, market cap, beta | `info.currentPrice`, `info.marketCap`, `info.beta` |
| Fundamentals | Debt / equity | `info.debtToEquity`, balance-sheet fallback |
| Fundamentals | ROE, ROIC | 5-year statements, `info` fallbacks |
| Fundamentals | Revenue (growth, TTM YoY) | `info.revenueGrowth` |
| Fundamentals | Operating margin | `info.operatingMargins`, Operating Income / Revenue fallback |
| Fundamentals | Net margin, FCF margin, dividend yield | `info` and statements |
| Fundamentals | Earnings growth | `info.earningsGrowth` |
| Valuation | P/E, forward P/E | `info.trailingPE` / `info.forwardPE`, price/EPS fallback |
| Valuation | PEG | `info.pegRatio`, `P/E ÷ earnings growth` fallback |
| Valuation | Fair value, margin of safety | The Graham estimate from `analysis_svc` |
| Analysts | Recommendation | `info.recommendationKey`; `recommendationMean` orders it |
| Analysts | Target % | `targetMeanPrice` vs price |
| Analysts | Risk (1–10) | `info.overallRisk` (governance risk; lower is better) |
| Context | Sector | `info.sector` |
| Our analysis | Checklist score, trend | `analysis_svc` |

The `pegRatio` field endpoint is ignored: it returns a different value from
`info.pegRatio` for the same ticker. `info.pegRatio` is the source.

## Color bands

Bands are **list-relative**, not fixed thresholds. For every clustered
numeric column:

1. Take the non-null values of the whole list.
2. Sort them and run deterministic 1D k-means with `k = 3` (seeds at the
   quantiles).
3. Sort the three centroids; the cut points are the midpoints between them.
4. Assign green/yellow/red by the column's direction.

| Direction | Columns |
|---|---|
| Higher is better (green = high) | ROE, ROIC, revenue growth, operating margin, net margin, earnings growth, FCF margin, dividend yield, target %, margin of safety, score |
| Lower is better (green = low) | Debt/equity, P/E, forward P/E, PEG, risk |

Special modes:

- **Sign only**: 1-year price growth. Green above 0, red below 0, gray at 0.
- **Category**: recommendation (buy green, hold yellow, sell red), trend
  (growing/improving green, stable/mixed/volatile yellow,
  declining/deteriorating red).
- **No color**: price, market cap, beta, fair value, sector.

Nulls stay gray. Bands are computed once per load over all rows, **before**
filters, so filtering never reshuffles the colors. The header tooltip shows the
cut points. The bands move when the list or its data changes.

The full definition and the k-means detail are in `doc/calculations/finance.md`
§20.

## Filters and sort

**Filters** narrow the rows:

- text search over ticker, name and sector;
- inclusive numeric min/max per column;
- one category filter per categorical column (recommendation, trend) plus a
  sector select under the ticker search.

A row with a missing value is excluded when a numeric filter is active.

**Sort** is a list of ordered layers. Each layer is one of:

- **band**: green → yellow → red, or the reverse;
- **value**: numeric ascending/descending;
- **category**: best first or worst first (recommendation, trend). Category
  fields show only these two directions. Recommendation order is Strong Buy >
  Buy > Hold > None > Sell > Strong Sell; missing, empty and `none` count as
  None. Overall trend order is Growing > Stable > Mixed > Deteriorating >
  Insufficient, with insufficient last; the overall filter lists only those
  five values.

Layers apply in order, with a stable ticker tie-break. Nulls sort last, except
the ranked recommendation None.
This reproduces the spreadsheet workflow: *prioritize green ROE, then sort by
margin of safety*.

Filters, sort layers and visible columns are saved per list in
`localStorage`, with a state version. A new default column migrates existing
saved screens once; column choices made after the migration are respected.

## API

| Method | Path | Use |
|---|---|---|
| GET | `/screener/lists` | List names, totals and sync state |
| POST | `/screener/lists` | Create an empty list (`{name}`) |
| PATCH | `/screener/lists/{id}` | Rename (`{name}`) |
| DELETE | `/screener/lists/{id}` | Delete the list and its cache |
| GET | `/screener/lists/{id}/symbols` | Lightweight ticker management |
| POST | `/screener/lists/{id}/symbols` | Bulk add (`{symbols}`) |
| DELETE | `/screener/lists/{id}/symbols/{symbol}` | Remove one |
| POST | `/screener/lists/{id}/symbols/remove` | Remove many (`{symbols}`) |
| GET | `/screener/lists/{id}` | Flat rows for the table |
| GET | `/screener/lists/{id}/symbols/{symbol}` | Full stored analysis |
| POST | `/screener/lists/{id}/sync` | Start a background refresh |
| GET | `/screener/lists/{id}/sync` | Poll progress |

The rows endpoint returns every row once. Filtering and sorting happen in the
browser; at a few hundred rows this is instant and avoids a server-side filter
language.

## Row summary

The rows response also carries the compact analysis:

- `criteria` — the eight checklist entries with value, threshold, unit,
  pass/fail and availability.
- `trend_metrics` — the verdict of each of the five trend metrics.

The table uses these for the Quality and Trends rails. The full analysis stays
on the per-symbol endpoint and is fetched only when a row expands.

## View

One page, `/screener`, under **Investments**.

- Page header: title and subtitle only.
- List block: the selected list name as the block title; row count,
  last sync and sync progress; list switcher, quick add, Manage lists and
  Refresh.
- Toolbar: search, Filters, Quality filters, Sort, Columns.
- Manage lists modal: a lists pane (new, rename, delete) and a tickers pane
  (search, select all, remove selected, per-row remove, bulk add).
- Quick add: one ticker added to the current list; the page reloads the
  rows and starts the background sync, which fetches only the missing symbol.
- Filter row under the header: min/max inputs, category selects and a sector
  select under the ticker search.
- Quality filters: each criterion `Any / Pass / Fail`, plus the overall trend.
- Sort panel: ordered layers with add/move/remove.
- Column picker.
- Quality rail: 4×2 criterion dots and `7/8 Strong` per row.
- Trends rail: five metric verdict bars plus the overall verdict per row.
- Table: ticker/name/sector in one cell, compact rails, banded cells, badges.
- The compact layout trades width for taller rows; the Sector column is gone
  and its filter lives under the ticker search.
- Row click or chevron expands the full analysis inline; multiple rows can stay
  open and the detail is cached per symbol. The screener does not use the
  analysis modal.

## Non-goals

- No whole-market discovery or automatic index membership.
- No server-side filtering or sorting.
- No live prices for the list; the sync-time price is shown.
- No saved named screens (the per-list browser state is enough for v1).
- No investment advice or recommendations generated by the app.

## Decisions

1. **Imported lists**, not the watchlist. Keeps the two views and their data
   sources separate.
2. **1D k-means k=3**, not fixed thresholds. The groups adapt to the list
   and the direction is configured per column.
3. **1-year price growth is sign-colored**, not clustered.
4. **`info.pegRatio`**, not the `pegRatio/raw` endpoint.
5. **`info.overallRisk`** is the 1–10 risk field. It is Yahoo's governance risk,
   not volatility; beta is available separately.
6. **Client-side screening**, because the row set is small.
7. **Analysis engine reused** so the watchlist and the screener cannot drift.

## Test plan

- Parse: valid tickers, comments, duplicates, invalid tokens.
- Lists: create, rename, delete, add, remove one, bulk add and bulk remove.
- Quality filters: criteria pass/fail and overall trend.
- Expansion: multiple open rows, cached detail, shared analysis component.
- Sync: mocked client, per-symbol failure, circuit open, fresh skip.
- Rows: flat mapping, stored detail, missing symbol.
- Bands: clustering, direction, sign, categories, nulls.
- Filters: text, numeric range, category.
- Sort: band then value, nulls last, no layers.
- View: rows render, text filter, inline detail, manage lists, empty state.
- Routes: list create, rename, delete, add and remove symbols, missing list and
  invalid ticker.
