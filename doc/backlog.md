# Implementation Backlog

Deferred, dependent work to pick up later. Each task resolves specific
decisions and produces concrete deliverables (usually a doc, a migration, or a
tested module). Tasks reference their FK documents so they can be picked up
without re-deriving design intent.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Pending |
| 🔄 | In progress |
| ✅ | Done |
| 🚧 | Blocked |

## Task Overview

| ID | Task | Depends on | Status |
|----|------|-----------|--------|
| B1 | Macro pipeline design (plan + schema + sources) | — | ✅ |
| B2 | Use cases UC-53 / UC-54 | B1 | ✅ |
| B3 | Backend schema + migration (`macro_series`) | B1 | ✅ |
| B4 | Macro sync service + scheduler | B3 | ✅ |
| B5 | Investment Market Cycle state engine (backend) | B3 | ✅ |
| B6 | Analytics endpoint `GET /analytics/investment-market-cycle` | B5 | ✅ |
| B7 | Frontend view `/investment-market-cycle` | B6 | ✅ |

Critical path: **B1 ✅ → B3 ✅ → B5 ✅ → B6 ✅ → B7 ✅** (complete).

All tasks in this feature are done.

---

## B1 · Macro Pipeline Design

**Status**: ✅ · **Depends on**: none

Design record for the macro data pipeline. Delivered as
`doc/datasources/macro.md` (sources, extraction, storage shape). The pipeline
is implemented by B3 + B4. Remaining source gap: `yield_curve_slope` (Japan,
Spain/Eurozone) and Japan CPI still have no source.

### Decisions resolved

1. **Storage model.** `macro_series` (registry: slug, provider, name, unit,
   source_url, update_frequency, last_synced_at) + `macro_series_observations`
   (`slug`, `obs_date`, `value`, unique on `slug+obs_date`), mirroring the
   `prices` / `currencies` time-series and upsert pattern. `provider` is
   nullable so an unsourced series can exist.
2. **Sources per market and indicator.** Per
   `doc/datasources/macro.md`:
   - Inflation: USA CPI YoY → BLS (`CUUR0000SA0`); Eurozone CPI YoY →
     Eurostat (`prc_hicp_manr`). Japan CPI YoY has no source yet. Global
     aggregate = derived.
   - Policy rate: USA keeps the `yfinance:^IRX` (13-week bill proxy); Japan →
     Bank of Japan (`IR01`); Eurozone → ECB Data API (`FM.D.U2.EUR.4F.KR.DFR.LEV`).
   - M2 growth: USA → FRED (`M2SL`, level, YoY derived); Japan → Bank of Japan
     (`MD02`, YoY); Eurozone → ECB Data Portal (YoY).
3. **Cadence and lag.** Monthly publication, about one-month release lag.
4. **Staleness and fallback.** Sync keeps last known data on outage
   (additive upsert); per-series errors surface in the sync result. Low-confidence
   flags already exist in `doc/derived/macro.md` (trend direction).

### Deliverables

- ✅ `doc/datasources/macro.md` — sources table, extraction, output shape.
- ✅ `doc/kpis/world.md` — resolved `<external>` tags to concrete sources.

---

## B2 · Planned Use Cases

**Status**: ✅ · **Depends on**: B1

Use cases for the Investment Market Cycle feature.

### Deliverables

- ✅ `doc/use_cases.md` — master-table rows (UC-53 Tier 7, UC-54 Tier 8).
- ✅ `doc/uc_7_analytics_reads.md` — UC-53 View Investment Market Cycle.
- ✅ `doc/uc_8_system_initiated.md` — UC-54 Sync Macro Indicators.

(The backlog originally reserved "UC-52/UC-53"; UC-52 was already the timezone
use case, so the feature uses UC-53/UC-54.)

---

## B3 · Schema and Migration

**Status**: ✅ · **Depends on**: B1

Implemented. Migrations `024_macro_series` (tables + seed), `025_ecb_deposit_rate_source`
and `026_official_macro_sources` (provider CHECK widened to
`ecb`/`boj`/`bls`/`eurostat`/`fred`, nullable provider/source_url, official-source
repointing).

### Decisions resolved

1. Column set per the `doc/datasources/macro.md` contract.
2. Unique / upsert key: `slug` + `obs_date`.
3. Index `idx_macro_obs_slug` for time-series reads.

### Deliverables

- ✅ Migration files (`024`–`026`).
- ✅ Query helpers in `backend/db/queries.py`.
- ✅ Schema tests.

---

## B4 · Macro Sync Service and Scheduler

**Status**: ✅ · **Depends on**: B3

Implemented: fetch, normalize, and store the macro series on a schedule.

### Decisions resolved

1. Per-provider fetchers: official sources — ECB Data API, Bank of Japan,
   BLS, Eurostat, FRED (`backend/services/macro_client.py`).
2. Value normalization: YoY derived at the source where the KPI is a growth
   rate (BLS CPI-U, BOJ M2); change-point reduction for policy-rate series.
3. Pacing and schedule: twice-daily cron (`macro.sync_hours_utc`) with a
   12-hour freshness skip.
4. Staleness: provider outage keeps last known data (additive upsert).
5. Manual trigger (`scripts/macro_sync.py`) and scheduled trigger
   (`macro_sync` APScheduler job).

### Deliverables

- ✅ Fetcher and service (`macro_client.py`, `macro_sync_svc.py`).
- ✅ APScheduler job.
- ✅ Tests.

---

## B5 · State Engine Backend

**Status**: ✅ · **Depends on**: B3

Implemented in `backend/services/market_cycle_engine.py` per
`doc/systems/market_cycle/state_engine.md`.

### Decisions resolved

1. Signal computation: `real_rates_high`/`_low`, `real_rates_declining`,
   `real_rates_climbing`, `hikes_resumed`, `hikes_stopped`, `cuts_stopped`,
   `first_cut_detected` (state-gated, persistent).
2. Transition statuses by consecutive months held (emerging 1 / near 2 /
   triggered 3), configurable.
3. Tie-hold rule and `ambiguous_confirmation`.
4. Per-scope configuration (`market_cycle.*` in `config.json`); the engine is a
   stateless replay.
5. Entry-signal derivation (`favourable` = High Real Rates; `strong` = First
   Rate Cut).

### Deliverables

- ✅ Engine module and unit tests (`tests/test_market_cycle_engine.py`).

---

## B6 · Analytics Endpoint

**Status**: ✅ · **Depends on**: B5

Implemented: `GET /analytics/investment-market-cycle?scope=` returns the engine
status object.

### Decisions resolved

1. Response contract: the §9 object as a Pydantic `MarketCycleStatus`.
2. `scope` validation: lowercase keys (`usa`, `japan`, `spain-eurozone`,
   `global`); unknown/unsourced scope → 400.
3. No-data: 400; the view renders a warning + empty state.

### Deliverables

- ✅ Endpoint and tests (`tests/test_market_cycle_endpoint.py`).
- ✅ `doc/subsystems/api_endpoints.md` switched to implemented.

---

## B7 · Frontend View

**Status**: ✅ · **Depends on**: B6

Implemented: the `/investment-market-cycle` page per its view spec.

### Decisions resolved

1. Diagram: hand-built SVG.
2. Animation: CSS pulse by status, honoring `prefers-reduced-motion`.
3. Colour mapping from the view spec's semantic scheme.
4. i18n keys with `en`/`es` parity.
5. Empty-state UI + scope selector (wired scopes enabled, others disabled).

### Deliverables

- ✅ Page + components (`StateDiagram`, `MarketCycleLegend`) and tests.
- ✅ Route registered in `doc/subsystems/UI.md`.
- ✅ i18n keys in both dictionaries.
- ✅ Frontend tests + tutorial.

---

## Non-Blocking Follow-ups

- Auto-refresh interval on the view (a later version may poll).
- Future `austrian-market-cycle` HLD. Separate deliverable. Its KPIs already
  share `doc/kpis/world.md`.

---

## Debt System

Design: [plans/debt.md](plans/debt.md) · UC-58. Ships as BE 0.36.0 / FE 0.40.0
(versions already bumped on this branch).

### Task Overview — Debt

| ID | Task | Depends on | Status |
|----|------|-----------|--------|
| B8 | Schema + migration `034_debt` | — | ✅ |
| B9 | Models and queries | B8 | ✅ |
| B10 | Debt engine (`debt_svc`) | B9 | ✅ |
| B11 | API and schedule integration | B10 | ✅ |
| B12 | Transaction integration and reconciliation | B11 | ✅ |
| B13 | `/debt` view | B11 | ✅ |
| B14 | Dashboard, sidebar, i18n, tutorial | B13 | ⬜ |
| B15 | Docs and release checks | B14 | ✅ |

Critical path: **B8 → B9 → B10 → B11 → B12**. B13 starts when B11 payloads are
stable; B14 follows B13.

---

### B8 · Schema + Migration

**Status**: ✅ · **Depends on**: none

### Deliverables

- Migration `034_debt`: `debts`, `debt_rates`, `debt_plan_entries`,
  `debt_payments`; `schedules.debt_id`; `DEBT_IN` / `DEBT_OUT` in the
  transactions CHECK and the cash-flow view.
- `schema.sql`, `PROFILE_TABLES`, the profile-delete order and the migration
  tests.

---

### B9 · Models and Queries

**Status**: ✅ · **Depends on**: B8

### Deliverables

- Enums and Pydantic bodies from the design.
- Profile-scoped queries in `db/debt_queries.py` and their tests.

---

### B10 · Debt Engine

**Status**: ✅ · **Depends on**: B9

### Deliverables

- Derived outstanding, accrued interest, payment allocation, installment
  formulas, rate resets, settlement and projection in `debt_svc`.
- Unit tests for every day count, mode and rejection case.

---

### B11 · API and Schedules

**Status**: ✅ · **Depends on**: B10

### Deliverables

- `routes/debt.py` and registration.
- Schedule ownership (`debt_id`), fire-time amounts, stop on settle/cancel and
  catch-up.
- API and scheduler tests.

---

### B12 · Transaction Integration and Reconciliation

**Status**: ✅ · **Depends on**: B11

### Deliverables

- Cash-flow signs, income/expense exclusion, labels.
- Edit/delete/type-change reconciliation for debt-linked transactions.
- Transaction and cash-flow tests.

---

### B13 · Debt View

**Status**: ✅ · **Depends on**: B11

### Deliverables

- `/debt` page: summary tiles, direction tabs, table, detail panel, modals,
  plan import, empty states, privacy.
- Page tests.

---

### B14 · Dashboard, Sidebar, i18n and Tutorial

**Status**: ✅ · **Depends on**: B13

### Deliverables

- Two dashboard cards, the Tracking sidebar section (with Income), i18n,
  tutorial definition and mock.
- Frontend checks.

---

### B15 · Docs and Release Checks

**Status**: ✅ · **Depends on**: B14

All debt tasks are done.

### Deliverables

- `views/debt.md`, `dashboard.md`, `UI.md`, `api_endpoints.md`, `database.md`,
  UC-58 status, roadmap check, changelogs.
- Full backend and frontend suites.

---

## Retirement Simulation

### Task Overview — Retirement

| ID | Task | Depends on | Status |
|----|------|-----------|--------|
| B16 | Design docs (plan, UC-59 to UC-63, calculations, view spec) | — | ✅ |
| B17 | Schema + migration `035_retirement_scenarios` + models/queries | B16 | ✅ |
| B18 | Retirement engine + API (`simulate` + scenario CRUD) | B17 | ✅ |
| B19 | `/retirement` view, components, i18n and sidebar | B18 | ✅ |
| B20 | Docs status, changelogs, version bumps and full suites | B19 | ✅ |

Critical path: **B16 → B17 → B18 → B19 → B20**.

### B16 · Design Docs

**Status**: ✅ · **Depends on**: none

### Deliverables

- `doc/plans/retirement.md` — modes, glossary, formulas, saved scenarios,
  decisions log.
- `doc/uc_10_retirement.md` — UC-59 to UC-63.
- `doc/subsystems/views/retirement.md`.
- `doc/calculations/finance.md` §18 and the inventory, UI, API, database and
  roadmap updates.

### B17 · Schema and Migration

**Status**: ✅ · **Depends on**: B16

### Deliverables

- Migration `035_retirement_scenarios`: profile-scoped `retirement_scenarios`
  table with the unique name key.
- `schema.sql`, `PROFILE_TABLES`, the profile-delete order and migration tests.
- Scenario models and queries.

### B18 · Engine and API

**Status**: ✅ · **Depends on**: B17

### Deliverables

- `retirement_svc` with the four pure calculations, the monthly schedule and the
  warnings.
- `POST /retirement/simulate` and the scenario CRUD routes.
- Service and route tests for the four modes, zero return, already-funded case
  and validation.

### B19 · Retirement View

**Status**: ✅ · **Depends on**: B18

### Deliverables

- `/retirement` page with the mode tabs, inputs, results, chart, milestones and
  saved-scenario card.
- Save/load/delete modal, i18n in EN/ES/JA, sidebar entry under Analysis.
- Page and component tests, plus the E2E page-load entry.

### B20 · Docs, Release and Suites

**Status**: ✅ · **Depends on**: B19

### Deliverables

- UC-59 to UC-63 status, view and plan status, view/API/database docs, README
  and roadmap check.
- BE `0.38.0` / FE `0.44.0` changelog entries.
- Full backend and frontend suites, `ruff`, `mypy`, `svelte-check`,
  `validate-i18n`, build and E2E.

All retirement tasks are done.

---

## Asset Analysis

### Task Overview — Asset Analysis

| ID | Task | Depends on | Status |
|----|------|-----------|--------|
| B21 | Design docs (plan, UC-64 to UC-66, calculations, view spec) | — | ✅ |
| B22 | Schema + migration `036_market_fundamentals` + fundamentals sync | B21 | ✅ |
| B23 | Asset analysis, fair value, checklist, trends and API | B22 | ✅ |
| B24 | `/asset-analysis` view, table, detail modal, trends and i18n | B23 | ✅ |
| B25 | Docs status, changelogs, version bumps and full suites | B24 | ✅ |
| B26 | Split-aware fair value and no growth cap | B23 | ✅ |

Critical path: **B21 → B22 → B23 → B24 → B25**.

### B21 · Design Docs

**Status**: ✅ · **Depends on**: none

### Deliverables

- `doc/plans/asset_analysis.md` — universe, data source, rate limits, fair
  value, checklist, five-year trends and decisions.
- `doc/uc_11_asset_analysis.md` — UC-64 to UC-66.
- `doc/subsystems/views/asset_analysis.md`.
- `doc/calculations/finance.md` §19 and the inventory, UI, API, database and
  datasource updates.

### B22 · Schema and Fundamentals Sync

**Status**: ✅ · **Depends on**: B21

### Deliverables

- Migration `036_market_fundamentals`: global cache table.
- `schema.sql`, migration tests and market-asset delete cleanup.
- `fundamentals_sync_svc`: one request per stock, 7-day freshness, 2-second
  pacing, single-flight and circuit breaker.
- Sync and cache tests.

### B23 · Asset Analysis and API

**Status**: ✅ · **Depends on**: B22

### Deliverables

- `analysis_svc`: metric extraction, fair value, checklist, five-year trends and
  verdicts.
- `GET /market/analysis`, `GET /market/analysis/{market_code}` and
  `POST /market/sync-fundamentals`.
- Formula, trend, route and validation tests.

### B24 · Asset Analysis View

**Status**: ✅ · **Depends on**: B23

### Deliverables

- `/asset-analysis` page under Investments: summary cards, sortable stock table,
  refresh and stale/error states.
- `StockAnalysisModal` with fundamentals, fair value, checklist and five-year
  trends.
- `Sparkline` component, i18n in EN/ES/JA, sidebar entry and icon.
- Page/modal tests and the E2E page-load entry.

### B25 · Docs, Release and Suites

**Status**: ✅ · **Depends on**: B24

### Deliverables

- UC-64 to UC-66 and view/plan status.
- View, API, database, datasource and calculation inventory updates.
- BE `0.39.0` / FE `0.45.0` changelog entries.
- Full backend and frontend suites, lint, type checks, build and E2E.

All asset analysis tasks are done.

### B26 · Split-aware Fair Value and No Growth Cap

**Status**: ✅ · **Depends on**: B23

The five-year trends are revenue, net income, FCF, net margin and ROE; none are
per-share, so the 5:1 split on 8001.T does not distort them. The fair value uses
the five-year net income CAGR, has no growth cap, normalizes percentage growth,
cross-checks EPS with `price / trailingPE`, and flags outlier values. The detail
shows the EPS/growth sources and warnings.

Any future EPS or dividend-per-share trend must be split-adjusted. 8001.T is the
reference example.

### Deliverables

- Five-year CAGR growth input and no growth cap.
- EPS/P-E cross-check, unit normalization and outlier warning.
- EPS/growth sources and warnings in the detail response and UI.
- Tests for the five-year CAGR, no cap, unit mismatch, EPS/P-E mismatch and
  outlier.

---

## Screener

### Task Overview — Screener

| ID | Task | Depends on | Status |
|----|------|-----------|--------|
| B27 | Design docs (plan, UC-67 to UC-70, calculations §20, view spec) | — | ✅ |
| B28 | Screener tables, import, background sync and rows/detail API | B27 | ✅ |
| B29 | `/screener` view, bands, filters, layered sort and i18n | B28 | ✅ |
| B30 | Docs status, changelogs, version bump and full suites | B29 | ✅ |
| B31 | Analysis rails and inline detail | B30 | ✅ |
| B32 | Lists with stable IDs, management modal and header sort cycle | B31 | ✅ |

Critical path: **B27 → B28 → B29 → B30 → B31 → B32**.

### B27 · Design Docs

**Status**: ✅

- `doc/plans/screener.md` — universe, data, sync, bands, filters, sort and API.
- `doc/uc_12_screener.md` — UC-67 to UC-70.
- `doc/calculations/finance.md` §20 — 1D k-means bands.
- `doc/subsystems/views/screener.md` — view spec.

### B28 · Screener Data and API

**Status**: ✅ · **Depends on**: B27

### Deliverables

- Migration `037_screener_universe` (`screener_symbols`, `screener_sync`).
- Ticker import, replace and delete.
- Background sync with progress, freshness skip, per-symbol errors, circuit
  breaker and the weekly scheduler job.
- Flat rows and the stored detail; reuses the asset-analysis engine.
- 1-year split-adjusted price return from the payload history.
- Tests: parse, import, sync, rows, detail, errors.

### B29 · Screener View

**Status**: ✅ · **Depends on**: B28

### Deliverables

- `/screener` page with the universe selector, import panel and background
  progress.
- Table, column picker, text/range/category filters and layered sort.
- 1D k-means bands, sign coloring for the 1-year price return and category
  badges.
- Per-universe browser state.
- Detail modal on row click; EN/ES/JA.
- Tests: clusters, bands, filters, sort, page interactions.

### B30 · Docs and Release

**Status**: ✅ · **Depends on**: B29

### Deliverables

- Status updates, README and roadmap.
- Backend and frontend changelogs; BE `0.40.0` / FE `0.46.0`.
- Full backend and frontend suites, lint, types, build and E2E.

### B31 · Analysis Rails and Inline Detail

**Status**: ✅ · **Depends on**: B29

- Row summary fields (`criteria`, `trend_metrics`) in the screener rows.
- Quality and Trends rails, quality filters, and inline expanded detail.
- Shared `StockAnalysisDetails` used by the screener and the Asset Analysis
  modal.

### B32 · Lists with Stable IDs and Management

**Status**: ✅ · **Depends on**: B31

- `screener_lists` and `list_id` on `screener_symbols`/`screener_sync`
  (migration `038_screener_lists`), preserving existing names, symbols,
  analyses and sync state.
- `/screener/lists` API: create, rename, delete, list symbols, add, remove one,
  bulk remove and list-scoped sync.
- Manage lists modal: lists pane plus ticker pane with search, select all,
  remove selected, per-row remove and bulk add.
- Saved browser state keyed by list ID, with the old name key migrated.
- Header sort cycle: sort, toggle, remove.
