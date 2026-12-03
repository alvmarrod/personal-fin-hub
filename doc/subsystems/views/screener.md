# View: Screener (`/screener`)

**Status**: implemented (BE 0.41.0 / FE 0.48.2).
**Source**: `frontend/src/routes/screener/+page.svelte`,
`frontend/src/lib/utils/screening.js`,
`frontend/src/lib/api/screener.js`.
**Design record**: `doc/plans/screener.md`. UC-67 to UC-70.

## Purpose

Exploratory screening of a broad, user-imported ticker universe. This is not
the watchlist deep dive; that view lives at `/asset-analysis`.

## Layout

```text
Screener

┌ S&P 500 ───────────────────────────────────────────────────────┐
│ Universe · 120 of 500 rows · Last sync 2026-12-03 12:00         │
│ [Switch universe v] [Add ticker ___] [Add] [Import] [Refresh]   │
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
| Loading | Spinner while the universe list and rows load. |
| No universes | Empty state with the Import action. |
| Universe with no symbols | Empty state inside the universe block; Add ticker and Import stay available. |
| Load error | Error card with Retry. |
| Sync running | Status line with `done / total`; the page polls every 3 seconds. |
| Sync failed | The status message shows the last error; stored rows stay visible. |
| Stale rows | A badge on the ticker cell when the row is older than 7 days. |

## Universe block

The table and its universe are one visible block.

- **Title**: the selected universe name, with an eyebrow label and the row
  count, last sync and sync progress.
- **Switch universe**: changes the selected list.
- **Add ticker**: adds one ticker to the current universe and starts the sync.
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
- **Quality filters** opens the criteria and trend filter panel.
- **Columns** opens the column picker.
- The row count is in the universe block header.

## Filter row

Under each column:

- numeric min/max inputs (inclusive);
- a select for recommendation and trend;
- a sector select under the ticker search.

A row with a missing value is excluded when its numeric filter is active.

## Quality filters

A panel with each of the eight criteria as `Any / Pass / Fail`, plus the overall
trend. The filters are combined with the metric filters and saved per universe.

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
- Colored numeric cells use the universe-relative bands; the header tooltip
  shows the cut points.
- Recommendation and trend render as badges.
- Row click or the chevron expands the full analysis inline; multiple rows can
  stay open.
- The detail is fetched on first expansion and cached per symbol. It shows the
  checklist, trends, fair value and fundamentals.
- The expanded Refresh action starts a universe refresh.

## Bands

See `doc/calculations/finance.md` §20.

- 1D k-means, `k = 3`, over the whole universe, before filters.
- Green/yellow/red by the column's direction.
- 1-year price growth is sign-colored: green above 0, red below 0.
- Recommendation and trend use fixed categories.
- Nulls are gray.

## Persistence

Per universe, in `localStorage` under `screener:{universe}`:

- a state version;
- filters, including the quality criteria and trend;
- sort layers;
- visible columns.

The state carries a version. When a new default column is added, existing saved
screens are migrated once; intentional column choices made after the migration
are respected.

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
