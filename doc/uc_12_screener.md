# Tier 12 — Screener

**Status**: ✅ implemented (BE 0.42.0 / FE 0.49.0).

Broad, exploratory screening of a user-imported ticker list. The watchlist
deep dive is in [uc_11_asset_analysis.md](uc_11_asset_analysis.md); the design
record is [plans/screener.md](plans/screener.md).

> Amounts stay in the asset's native currency. The screener does not apply the
> display currency.

## UC-67: Manage lists

**Status**: ✅ implemented (BE 0.42.0 / FE 0.49.0).

**Trigger**: The user opens `/screener` and clicks *Manage lists*.

**Main flow**:

1. The modal shows the existing lists and the selected list's tickers.
2. The user can create an empty list, rename the selected list, or delete it.
3. Tickers can be bulk-added (one per line or comma-separated), removed one by
   one, or selected and removed in bulk.
4. The app normalizes tickers to uppercase and drops duplicates, comments and
   invalid tokens.
5. After each change the page reloads the lists and the selected list's rows.

### Quick add to an existing list

From the list block header, the user enters one ticker and clicks *Add*.

1. The ticker is validated and uppercased.
2. It is appended to the current list.
3. The page reloads the rows and starts the background sync. Because fresh rows
   are skipped, only the new ticker is fetched.
4. An existing ticker or an invalid token shows an inline message.
5. The control is disabled while a sync is running.

**Rules**:

- A list name is required and must be unique.
- Renaming a list keeps its symbols, analyses and saved screen state.
- Adding tickers does not fetch data. Names, sectors and fundamentals load on
  sync.
- Deleting a list removes its symbols and cached analyses.

**API**: `GET/POST /screener/lists`, `PATCH/DELETE /screener/lists/{id}`,
`GET /screener/lists/{id}/symbols`,
`POST /screener/lists/{id}/symbols`,
`DELETE /screener/lists/{id}/symbols/{symbol}`,
`POST /screener/lists/{id}/symbols/remove`.

**UI pages**: `/screener` — Manage lists modal.

## UC-68: Sync a list

**Status**: ✅ implemented (BE 0.42.0 / FE 0.49.0).

**Trigger**: The user clicks *Refresh data*, or the weekly scheduler job runs.

**Main flow**:

1. The API starts a background sync and returns immediately.
2. The sync fetches `GET /symbol/{ticker}` once per symbol, 2 seconds apart.
3. Each response is analysed with the same engine as Asset Analysis, plus the
   1-year split-adjusted price return from `history`.
4. A compact analysis JSON is stored per symbol.
5. The page polls the status and reloads the rows when the run finishes.

**Rules**:

- Fresh rows (under 7 days) are skipped unless the refresh is full.
- A failed symbol keeps its old row and is counted in `failed`.
- The circuit breaker stops the run when the provider is unavailable.
- One sync per list at a time.
- First S&P 500 sync is about 17 minutes.

**API**: `POST /screener/lists/{id}/sync`,
`GET /screener/lists/{id}/sync`.

**UI pages**: `/screener` — Refresh and progress line.

## UC-69: Filter and rank the rows

**Status**: ✅ implemented (BE 0.42.0 / FE 0.49.0).

**Trigger**: The user types in the search box, opens *Filters*, or adds a sort
layer.

**Main flow**:

1. The page loads every row once.
2. Text, numeric-range and category filters narrow the rows.
3. The quality filter panel narrows the rows by any of the eight criteria
   (`Any / Pass / Fail`) and the overall trend.
4. The page computes the green/yellow/red bands per numeric column over the
   whole list, before filtering.
5. Sort layers apply in order: band (green first or red first), value
   (ascending/descending) or category (best/worst first).
6. The row count updates immediately.

**Rules**:

- A numeric filter excludes rows with a missing value.
- A criterion filter excludes rows where the criterion is unknown.
- Recommendation sorts Strong Buy > Buy > Hold > None > Sell > Strong Sell;
  missing, empty and `none` values count as None.
- Overall trend sorts Growing > Stable > Mixed > Deteriorating > Insufficient;
  the trend filter lists only those five values.
- Nulls sort last in every direction, except the recommendation None rank.
- Filters, sort layers and visible columns are saved per list in the
  browser.
- Color bands are list-relative; a refresh can move the cut points.
- Header sort cycles: first click sorts, second toggles the direction, third
  removes the simple column sort. Band layers added in the sort panel are
  separate.

**API**: `GET /screener/lists/{id}`.

**UI pages**: `/screener` — toolbar, filter row, sort panel, table.

**See**: `doc/calculations/finance.md` §20.

## UC-70: Inspect one symbol

**Status**: ✅ implemented (BE 0.42.0 / FE 0.49.0).

**Trigger**: The user clicks a table row or its chevron.

**Main flow**:

1. The row expands inline under the table.
2. The page requests the stored analysis for the symbol and caches it.
3. The expanded panel shows the fundamentals, fair value, checklist and
   five-year trends.
4. Multiple rows can stay open.
5. The expanded Refresh action starts a list refresh.

**Rules**:

- The screener does not open the analysis modal; that stays in Asset Analysis.
- The detail is fetched only on first expansion.
- An unsynced symbol shows the load error and the Refresh action.

**API**: `GET /screener/lists/{id}/symbols/{symbol}`.

**UI pages**: `/screener` — row click or chevron.

**See**: `doc/plans/screener.md`,
`doc/subsystems/views/screener.md`.
