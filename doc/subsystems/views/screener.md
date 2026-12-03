# View: Screener (`/screener`)

**Status**: implemented (BE 0.40.0 / FE 0.46.0).
**Source**: `frontend/src/routes/screener/+page.svelte`,
`frontend/src/lib/utils/screening.js`,
`frontend/src/lib/api/screener.js`.
**Design record**: `doc/plans/screener.md`. UC-67 to UC-70.

## Purpose

Exploratory screening of a broad, user-imported ticker universe. This is not
the watchlist deep dive; that view lives at `/asset-analysis`.

## Layout

```text
Screener                                  [Universe v] [Import] [Refresh]
Search... [Filters] [Sort] [Columns]                         120 of 500 rows

[ optional import panel, filter row, sort panel or column picker ]

Ticker / Name    Sector  Annual growth  D/E  ROE  Rev growth  Op margin  P/E ...
AAPL Apple Inc.  Tech    +23.9%         40%  150% +8%         +33%       39.4
...
```

## States

| State | Behavior |
|---|---|
| Loading | Spinner while the universe list and rows load. |
| No universes | Empty state with the Import action. |
| Universe with no symbols | Empty state pointing at Import. |
| Load error | Error card with Retry. |
| Sync running | Status line with `done / total`; the page polls every 3 seconds. |
| Sync failed | The status message shows the last error; stored rows stay visible. |
| Stale rows | A badge on the ticker cell when the row is older than 7 days. |

## Header

- **Universe selector**: switches between imported lists.
- **Import tickers**: opens the import panel.
- **Refresh data**: starts a background sync for the current universe.

## Import panel

- Universe name.
- Ticker textarea: one per line or comma-separated; `#` starts a comment.
- Replace toggle.
- Import, Cancel and Delete universe.

## Toolbar

- Text search over ticker, name and sector.
- **Filters** toggles a filter row under the table header.
- **Clear filters** appears when any filter is active.
- **Sort** opens the layer panel.
- **Columns** opens the column picker.
- Row count: shown / total.

## Filter row

Under each column:

- numeric min/max inputs (inclusive);
- a select for sector, recommendation and trend.

A row with a missing value is excluded when its numeric filter is active.

## Sort panel

An ordered list of layers. Each layer has a field and a mode:

- **value**: low to high or high to low;
- **band**: green first or red first (clustered fields only);
- **category**: best first or worst first (recommendation, trend).

Layers can be added, moved up/down and removed. The first layer is the primary
sort; later layers break ties. Ticker is the final tie-break. Nulls always sort
last.

## Table

- Ticker and name are sticky on the left.
- Columns default to Sector, Annual growth (1-year price), Debt/equity, ROE,
  Revenue growth, Operating margin, P/E, PEG, Recommendation, Risk (1–10) and
  Target %.
- The column picker adds the rest: price, market cap, beta, ROIC, net margin,
  earnings growth, FCF margin, dividend yield, forward P/E, fair value, margin
  of safety, checklist score and trend.
- Colored numeric cells use the universe-relative bands; the header tooltip
  shows the cut points.
- Recommendation and trend render as badges.
- Row click opens `StockAnalysisModal` with the stored analysis.
- The modal's refresh button starts a universe refresh.

## Bands

See `doc/calculations/finance.md` §20.

- 1D k-means, `k = 3`, over the whole universe, before filters.
- Green/yellow/red by the column's direction.
- 1-year price growth is sign-colored: green above 0, red below 0.
- Recommendation and trend use fixed categories.
- Nulls are gray.

## Persistence

Per universe, in `localStorage` under `screener:{universe}`:

- filters;
- sort layers;
- visible columns.

The universe name itself is not persisted; the first universe loads on open.

## API

| Method | Path |
|---|---|
| GET | `/screener/universes` |
| POST | `/screener/universes/{universe}/symbols` |
| DELETE | `/screener/universes/{universe}` |
| GET | `/screener/universes/{universe}` |
| GET | `/screener/universes/{universe}/symbols/{symbol}` |
| POST | `/screener/universes/{universe}/sync` |
| GET | `/screener/universes/{universe}/sync` |

## Currency and performance

- Amounts stay in the asset's native currency. Price and market cap are not
  converted; the explorer is intended for one market at a time (for example,
  the S&P 500).
- All rows are loaded once and filtered/sorted in the browser. A few hundred
  rows are instant; revisit the design above a few thousand.

## i18n

All labels, states and column names are localized in EN, ES and JA. Field names
under `screener.column.*`; recommendations under `screener.rec.*`; sort and
filter labels under `screener.sort.*`. Trend labels reuse `analysis.trend.*`.
