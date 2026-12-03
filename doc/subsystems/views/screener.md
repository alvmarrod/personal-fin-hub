# View: Screener (`/screener`)

**Status**: implemented (BE 0.42.0 / FE 0.49.0).
**Source**: `frontend/src/routes/screener/+page.svelte`,
`frontend/src/lib/utils/screening.js`,
`frontend/src/lib/api/screener.js`.
**Design record**: `doc/plans/screener.md`. UC-67 to UC-70.

## Purpose

Exploratory screening of a broad, user-imported ticker list. This is not
the watchlist deep dive; that view lives at `/asset-analysis`.

## Layout

```text
Screener

┌ S&P 500 ───────────────────────────────────────────────────────┐
│ List · 120 of 500 rows · Last sync 2026-12-03 12:00         │
│ [Switch list v] [Add ticker ___] [Add] [Manage lists] [Refresh] │
├─────────────────────────────────────────────────────────────────┤
│ Search... [Filters] [Quality filters] [Sort] [Columns]          │
│                                                                 │
│ Ticker / Name    | Quality | Trends | 1y ...                   │
│ ▸ AAPL           | ●●●●    | ▮▮▮▮▮  | +23.9%                    │
│   Apple Inc.     | ●●●●    | Growing|                           │
│   Technology     | 7/8 Strong |     |                           │
│ ▾ MSFT           | ●●●●    | ▮▮▮▮▯  | -5%                       │
│   Microsoft Corp.| ●●●○    | Mixed  |                           │
│   ┌ full checklist + five-year trends + fair value ───────────┐ │
│   └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

## States

| State | Behavior |
|---|---|
| Loading | Spinner while the lists and rows load. |
| No lists | Empty state with the Manage lists action. |
| List with no symbols | Empty state inside the list block; Add ticker and Manage lists stay available. |
| Load error | Error card with Retry. |
| Sync running | Status line with `done / total`; the page polls every 3 seconds. |
| Sync failed | The status message shows the last error; stored rows stay visible. |
| Stale rows | A badge on the ticker cell when the row is older than 7 days. |

## List block

The table and its list are one visible block.

- **Title**: the selected list name, with an eyebrow label and the row
  count, last sync and sync progress.
- **Switch list**: changes the selected list.
- **Add ticker**: adds one ticker to the current list and starts the sync.
- **Manage lists**: opens the list management modal.
- **Refresh data**: starts a background sync for the current list.

## Manage lists modal

Two panes:

- **Lists**: select a list; create an empty list; rename it; delete it.
- **Tickers**: search; select all; clear the selection; remove selected;
  remove one ticker; bulk-add a textarea (one per line or comma-separated,
  `#` starts a comment).

A list is addressed by its stable ID, so renaming does not move its symbols or
cached analyses. The old Import panel is gone.

## Toolbar

- Text search over ticker, name and sector.
- **Filters** toggles a filter row under the table header.
- **Clear filters** appears when any filter is active.
- **Sort** opens the layer panel.
- **Quality filters** opens the criteria and trend filter panel.
- **Columns** opens the column picker.
- The row count is in the list block header.
- Header sort cycles: first click sorts, second toggles, third removes the
  simple column sort. Band layers added in the sort panel are separate.

## Filter row

Under each column:

- numeric min/max inputs (inclusive);
- a select for recommendation and trend;
- a sector select under the ticker search.

A row with a missing value is excluded when its numeric filter is active.

## Quality filters

A panel with each of the eight criteria as `Any / Pass / Fail`, plus the overall
trend. The filters are combined with the metric filters and saved per list.

## Sort panel

An ordered list of layers. Each layer has a field and a mode:

- **value**: low to high or high to low;
- **band**: green first or red first (clustered fields only);
- **category**: best first or worst first (recommendation, trend). Category
  fields do not offer numeric directions. Recommendation order is **Strong Buy
  > Buy > Hold > None > Sell > Strong Sell**; missing, empty and literal `none`
  count as None, and `outperform`/`underperform` map to Buy/Sell.
- **Overall trend order**: Growing > Stable > Mixed > Deteriorating >
  Insufficient, with insufficient last. The overall trend filter lists only
  those five values; the metric-level improving/volatile/declining remain on
  the five bars and are not overall trend options.

Layers can be added, moved up/down and removed. The first layer is the primary
sort; later layers break ties. Ticker is the final tie-break. Nulls sort last,
except the ranked recommendation None.

## Table

- Ticker, name and sector are sticky on the left in one cell; the expand
  chevron sits in that cell.
- Columns default to Quality, Trends, 1y, Debt/equity, ROE, Revenue, Operating
  margin, P/E, PEG, Recommendation, Risk and Target %.
- **Quality** shows a 4×2 dot grid (green/red/gray) and `7/8 Strong`; each dot
  has a value/threshold/pass tooltip.
- **Trends** shows five metric verdict bars (revenue, net income, FCF, net
  margin, ROE) with the overall verdict below; each bar has a tooltip.
- `1y` is the 1-year price return; `Revenue` is the revenue growth rate (TTM
  YoY). The short headers carry the full names in their tooltips.
- The compact layout trades horizontal width for taller rows: the ticker,
  Quality and Trends cells are about three lines.
- The column picker adds the rest: price, market cap, beta, ROIC, net margin,
  earnings growth, FCF margin, dividend yield, forward P/E, fair value, margin
  of safety, checklist score and trend.
- Colored numeric cells use the list-relative bands; the header tooltip
  shows the cut points.
- Recommendation and trend render as badges.
- Row click or the chevron expands the full analysis inline; multiple rows can
  stay open.
- The detail is fetched on first expansion and cached per symbol. It shows the
  checklist, trends, fair value and fundamentals.
- The expanded Refresh action starts a list refresh.

## Bands

See `doc/calculations/finance.md` §20.

- 1D k-means, `k = 3`, over the whole list, before filters.
- Green/yellow/red by the column's direction.
- 1-year price growth is sign-colored: green above 0, red below 0.
- Recommendation and trend use fixed categories.
- Nulls are gray.

## Persistence

Per list, in `localStorage` under `screener:list:{id}`:

- a state version;
- filters, including the quality criteria and trend;
- sort layers;
- visible columns.

The state carries a version. When a new default column is added, existing saved
screens are migrated once; intentional column choices made after the migration
are respected. The old name-keyed `screener:{name}` state is copied to the new
ID key on first load.

The list name itself is not persisted; the first list loads on open.

## API

| Method | Path |
|---|---|
| GET | `/screener/lists` |
| POST | `/screener/lists` |
| PATCH | `/screener/lists/{id}` |
| DELETE | `/screener/lists/{id}` |
| GET | `/screener/lists/{id}/symbols` |
| POST | `/screener/lists/{id}/symbols` |
| POST | `/screener/lists/{id}/symbols/remove` |
| DELETE | `/screener/lists/{id}/symbols/{symbol}` |
| GET | `/screener/lists/{id}` |
| GET | `/screener/lists/{id}/symbols/{symbol}` |
| POST | `/screener/lists/{id}/sync` |
| GET | `/screener/lists/{id}/sync` |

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
