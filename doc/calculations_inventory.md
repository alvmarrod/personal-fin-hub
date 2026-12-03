# Calculations Inventory

This document inventories every UI component across all views and maps it to its corresponding calculation as defined in `calculations/finance.md`.

> **Timezone note**: All date parameters and `date X` references throughout this inventory are profile-tz calendar dates. Timestamps displayed in the UI are converted from UTC to the profile timezone. See `doc/timezone_model.md`.

## Legend

| Status | Meaning |
|--------|---------|
| ✅ | Correct and aligned with `calculations/finance.md` |
| ❌ | Mismatch — implementation does not match the documented calculation |
| ⚠️ | Not defined in `calculations/finance.md` — needs review or future definition |
| 📋 | Planned — documented in `calculations/finance.md` §18, not implemented |

---

## Dashboard (`/`)

All dashboard components support currency conversion via `display_currency` parameter (Section 9). Values are converted to the selected display currency before aggregation.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Select | Display Currency | Section 9: Currency Conversion | ✅ | Currency selector in header, defaults to USD. Passes `display_currency` to all API calls. |
| MetricCard | Portfolio Value | Section 5: Total Portfolio Value at Date X | ✅ | `total_portfolio_value = total_asset_value + total_cash`. All values converted to display currency. |
| MetricCard | Cash Balance | Section 2.2: Total Cash at Date X | ✅ | `get_cash_balance_by_currency()` — snapshot-aware, sums all entity/currency pairs after conversion. |
| MetricCard | Total Invested | Section 6: Total Return (`total_invested`) | ✅ | Sum of `total_cost` for all holdings, converted to display currency. |
| MetricCard | Total Return | Section 6: Total Return | ✅ | `total_return = total_investments_value + total_cash - total_invested`, displayed as percentage. |
| MetricCard | Unrealized P&L | Section 12 | ✅ | Client-side percentage relative to `total_invested` (cost basis of currently held positions); tooltip documents the base. |
| MetricCard | Realized P&L | Section 11 + Section 16 | ✅ | All-time realized gains converted at latest rates; client-side percentage relative to `total_invested`. Intentionally different base than the Performance page's sold-cost-basis `realized_pl_pct` (Section 11.3). |
| LineChart | Historical Portfolio Value | Section 5: Total Portfolio Value at Date X | ✅ | `get_historical_values(display_currency=...)` — includes both asset values and cash balance at each date point, all converted. |
| ArcChart (doughnut) | By Entity | Section 7.1: By Entity | ✅ | `_get_allocation_by_entity(display_currency=...)` — merges investment holdings + cash per entity, converted. Holdings are per-entity positions (Section 4). |
| ArcChart (pie) | By Asset Class | Section 7.2: By Asset Class | ✅ | `get_asset_allocation('asset_class', display_currency=...)` — groups assets by class + adds CASH, converted. |
| GroupedTable | Asset Class × Entity Summary | Section 4: Holdings by Entity at Date X | ✅ | `get_holdings_by_entity(display_currency=...)` — merges investments + cash under `CASH` asset class per entity, converted. Investments are per-entity positions (Section 4). |

---

## Entities (`/entities`)

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Table column (per asset class) | Dynamic (e.g. "VI", "FI") | Section 3.3: Asset Value | ✅ | `getEntityValue(entityId, assetClass)` — filters `holdingsByEntity` by entity + asset class, sums `current_value`. |
| Table column | Liquidity | Section 2.1: Cash Balance at Date X (per entity) | ✅ | `getEntityLiquidity(entityId)` — filters `holdingsByEntity` where `asset_class === 'CASH'`, sums `current_value`. |
| Table column | Assets | Section 3.3: Asset Value | ✅ | `getEntityAssets(entityId)` — filters `holdingsByEntity` where `asset_class !== 'CASH'`, sums `current_value`. |
| LineChart | Historical Value — {Entity Name} | Section 4: Holdings by Entity at Date X | ✅ | `get_historical_values(entityId, displayCurrency)` — includes both asset values (per-entity quantity × price) and cash balance for the entity at each date point, all converted to display currency. |
| Warning icon | (no label, tooltip) | Not defined | ⚠️ | Shows when entity has dependents (transactions, balance snapshots, or schedules). Disables delete button. Purely a UI guard, not a financial calculation. |

---

## Currencies (`/currencies`)

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| MetricCard (per currency) | Total Holdings by Currency (incl. Cash) | Section 15.3: Total Exposure per Currency | ✅ | Combines `holdingsData.latest_raw[code]` (investment value in currency) + `cashBalances` grouped by currency. |
| StackedAreaChart | Holdings Over Time | Section 15.3 over time | ✅ | Combines `holdingsData.series` (investment values over time per currency) + `cash-by-currency-history` (cash balance over time per currency). |
| LineChart | Exchange Rate History | Not defined | ⚠️ | Displays historical exchange rates from `/currencies/rate-chart`. Purely informational — shows rate trends, not used in any portfolio calculation. |
| Select | Display Currency | Not defined | ⚠️ | UI control that sets the `display_currency` query parameter for the holdings endpoint. Affects how holdings are grouped, not a calculation itself. |
| Select | Base Currency | Not defined | ⚠️ | UI control that sets the `base_currency` for the rate chart. Purely informational. |
| Button | Sync Rates | Not defined | ️ | Triggers `POST /currencies/sync` to fetch latest exchange rates. An action, not a calculation. |

---

## Income (`/income`)

All income page aggregation components support currency conversion via `display_currency` parameter (Section 9). The Income Sources table displays values in their native currency, while metric cards and charts convert to the selected display currency.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Select | Display Currency | Section 9: Currency Conversion | ✅ | Currency selector in header, defaults to USD. Passes `display_currency` to API calls. |
| Warning | Rate Info Callout | Section 9: Currency Conversion | ✅ | Shows when conversion is applied. Displays latest rate timestamp and rates used. |
| MetricCard | Realized This Month | Not defined | ✅ | Sums `total_value` from `cashFlow` API for transactions of type `INCOME` within the current month. Converted to display currency. |
| MetricCard | Projected This Month | Not defined | ✅ | Backend projection via `projectedIncome` API: generates recurring schedule occurrences for the current month. Converted to display currency. |
| MetricCard | Next Month | Not defined | ✅ | Same projection logic as "Projected This Month" but for the next calendar month. Converted to display currency. |
| MetricCard | Projected (Range) | Not defined | ✅ | Total sum of projected schedule occurrences for the periods visible in the selected chart range. Converted to display currency. |
| MetricCard | Active Sources | Not defined | ✅ | Count of unique entity-currency-category combinations from projected income. A simple count, not a financial calculation. |
| StackedBarChart | Income by Type | Not defined | ✅ | Grouped by income category (Salary, Other, Dividends, Interest, Cashback). Category resolved server-side: explicit `income_category` on the transaction/schedule wins; legacy rows fall back to income into an `EMPLOYER` entity → Salary, else Other. Two datasets per category: realized (from `incomeBySource` API, grouped by month) and projected (from `projectedIncome` API). All values converted to display currency. |
| Table | Income Sources | Not defined | ✅ | Per source-currency-category: category badge, realized (this month), projected (this month), total (all periods), schedule description/periodicity, next payment date. **Displays in native currency** (no conversion). |
| Table | Recent Income Transactions | Not defined | ⚠️ | Raw transaction data filtered to `INCOME` type excluding `income_category='dividends'`, sorted by timestamp descending, paginated at 10 per page. |
| Table | Dividends | Not defined | ⚠️ | Raw transaction data filtered to `income_category='dividends'`, sorted by timestamp descending, paginated at 10 per page. |

---

## Transactions (`/transactions`)

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Table | (main transactions table) | Not defined | ⚠️ | Displays raw transaction data with client-side filtering by time range, type, entity, and currency. Columns: Date, Type, Entity, Amount, Currency, Category, Notes. Paginated at 20 per page. No aggregation — pure data listing. |
| Filter bar | Time presets (3m, 6m, 1y, All, Custom) | Not defined | ⚠️ | Client-side date range filter. Notably `6m` = -3 months to +3 months (future-inclusive). Not a calculation, a UI control. |
| Filter bar | Type filters (All, Income, Expenses, Investment) | Not defined | ⚠️ | Client-side type filter mapping: `income` = `[INCOME]`, `expense` = `[MONEY_OUT]`, `investment` = `[INVESTMENT_BUY, INVESTMENT_SELL]`. UI control. |
| Filter bar | Entity dropdown | Not defined | ⚠️ | Client-side entity filter. UI control. |
| Filter bar | Currency dropdown | Not defined | ️ | Client-side currency filter. UI control. |
| Badge | Type | Not defined | ️ | Color-coded label: `success` (INCOME), `danger` (MONEY_OUT), `primary` (INVESTMENT_BUY), `info` (INVESTMENT_SELL). Purely visual. |
| Badge | Currency | Not defined | ⚠️ | Always `badge-info` style. Purely visual. |
| Badge | Category | Not defined | ⚠️ | `badge-warning` showing `income_category` for `INCOME` rows, `investment_transaction_category` (NORMAL/DCA/REBALANCE) for investment rows, else `-`. Purely visual. |

---

## Balance Snapshots (`/balance-snapshots`)

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Table | (snapshots table) | Section 8: Balance Snapshots (data display) | ✅ | Displays raw snapshot data: Date, Entity, Currency, Amount, Notes. Sorted by timestamp descending, paginated at 20 per page. Direct CRUD data, no derived calculation. |
| Filter | Entity dropdown | Not defined | ⚠️ | Client-side entity filter. UI control. |

---

## Performance (`/performance`)

All performance page aggregation components support currency conversion via `display_currency` (Section 9 / Section 16). The Realized Gains table displays values in their native currency, while metric cards convert to the selected display currency.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Select | Display Currency | Section 16 | ✅ | Currency selector in page header, defaults to EUR in the UI store. Passes `display_currency` (and `locale`) to the analytics API. |
| MetricCard | Portfolio Value | Section 5: Total Portfolio Value at Date X | ✅ | `total_portfolio_value`, converted to display currency (Section 9). |
| MetricCard | Total Invested Now | Section 10.2: Cost Basis of a Position | ✅ | `total_invested_now` = sum of remaining FIFO lots' cost (aggregated across the asset's per-entity queues), converted to display currency (Section 9). |
| MetricCard | Unrealized P&L % | Section 12.1 | ✅ | `unrealized_pl_pct` relative to `total_invested_now`. Delta styling (▲/▼ + color) via `valueVariant`. |
| MetricCard | Unrealized P&L | Section 12 | ✅ | `total_unrealized_pl` = current value − cost basis, converted to display currency at latest rate (Section 9). |
| MetricCard | Total Invested Historic | Section 16.3 | ✅ | `total_invested_historic` converted per buy at each purchase date's rate (rule-independent). Rate fallback flags reported via `rate_fallbacks`. |
| MetricCard | Realized P&L % (Trading) | Section 11.3 + Section 16.2 | ✅ | `realized_pl_pct` = trading P&L ÷ display-currency cost basis of sold lots; per-sale conversion under the frozen fiscal rule via `ConvertedSale.cost_basis_display`. `0.0` when nothing sold. Delta styling via `valueVariant`. |
| MetricCard | Realized P&L (Trading) | Section 16.2 | ✅ | `total_realized_pl` converted per sell via its frozen `fiscal_rule` snapshot (period-based; locale-inferred default when NULL). Dividends are counted separately in the Income group. |
| MetricCard | Dividends | Section 14.3 | ✅ | `total_dividends` converted at each payment-date rate; sub-line shows `dividend_yield_pct` (÷ invested historic). |
| MetricCard | Interest | Section 14.3 | ✅ | `total_interest` converted at each payment-date rate; shown separately (cash-derived, excluded from Total Return). |
| MetricCard | Total Return | Section 6 (performance variant) | ✅ | `total_return_pct` = (unrealized + realized trading + dividends) / invested historic, with the §16.3 denominator. |
| MetricCard | Total Return (Amount) | Section 6 (performance variant) | ✅ | `total_return`, same numerator as the % card as an absolute display-currency amount. |
| Table | Realized Gains | Section 11 (native, rule-independent) | ✅ | Per-row native FIFO P&L in the asset's currency — no display conversion. All 9 columns sortable client-side (default: sell date descending; numeric columns descending on first click — see UI.md sortable-table pattern). |

---

## Tax (`/tax`)

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Select | Ruleset | Section 17.1 | ✅ | Ruleset selector (spain/japan/default/latest/none); drives fiscal-year start and fallback rule. |
| Select | Display Currency | Section 17 | ✅ | Currency selector; passes `display_currency` + `locale` + `ruleset`. |
| Table | Fiscal years | Section 17.5 | ✅ | `fiscal_years` grouped by the ruleset's fiscal-year start; per-year realized gains + dividends + total. |
| Column | Realized gains | Section 17.2 | ✅ | `realized_gains_taxable` = rule-converted P&L minus exemption; losses pass through. |
| Column | Dividends | Section 17.3 | ✅ | `dividends_taxable` = gross converted at payment date minus exemption. |
| Row | Total taxable | Section 17 | ✅ | Sum of realized gains + dividends across years. |
| Callout | Rate fallback warning | Section 16.4 / 17 | ✅ | Shown when `rate_fallbacks` is non-empty. |
| Text | Default Ruleset | Section 17.13 | ✅ | Locale-inferred or profile override; displayed in Settings + Tax page header. |
| Column | Tax Owed | Section 17.9 | ✅ | Computed tax per year from ruleset brackets (progressive or flat). |
| Column | Tax Source | Section 17.11 | ✅ | Badge: `computed` (from brackets) or `confirmed` (user-entered). |
| Table | Tax Rates (Settings) | Section 17.8 | ✅ | Per-ruleset/category/year bracket table; full CRUD. |
| Modal | Tax Rate CRUD | Section 17.8 | ✅ | Create/edit form for tax brackets (ruleset, category, from/to, rate, year). |
| Row | Items expandable | Section 17.12 | ✅ | Click year row to expand: itemized sells/dividends with rule, tax, source. |

---

## Investment Market Cycle (`/investment-market-cycle`)

Implemented. The rows below map the view's components to the engine contract
(`doc/systems/market_cycle/state_engine.md`); the view renders the engine
status object and reads no `calculations/finance.md` section.

| Component | Title / Label | Calculation | Status | Current Implementation |
|-----------|--------------|-------------|--------|----------------------|
| Diagram | State machine | engine contract (`doc/systems/market_cycle/state_engine.md` §9) | ✅ | `StateDiagram.svelte` (SVG): active state highlighted; outgoing edges animate by status. |
| Panel | Key metrics | engine §4/§9 (`metrics`) | ✅ | `MetricsPanel.svelte`: the six inputs with level/direction, `prev_value`, `delta`. |
| Panel | Transition signals | engine §4/§9 (`signals`) | ✅ | `TransitionSignals.svelte`: each outgoing transition's signals, values, conditions, and formulas (approaching expanded). |
| Badge | Entry signal | engine §9 | ✅ | `entry_signals` — `favourable` (High Real Rates), `strong` (First Rate Cut). |
| Chip | Ambiguous confirmation | engine §6 | ✅ | Rendered when `ambiguous_confirmation` is set (tie-hold). |

The metric and signal **values** come from the world/derived KPI layers (their
mathematics is registered below); the engine adds the condition evaluation, the
threshold, the trend direction, and the formula descriptor (`real_rate`,
`slope_step`) that the view renders.

---

## Retirement (`/retirement`)

Implemented. All amounts are in today's money in the display currency. The engine
is pure; the view stores only optional named scenario inputs. See
`doc/plans/retirement.md` and UC-59 to UC-63.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Selector | Mode tabs | Not defined — UI control | ✅ | `routes/retirement/+page.svelte`: four tabs that switch the input set. |
| MetricCard | Monthly income / Required capital / Monthly contribution | §18.4 | ✅ | `services/retirement_svc.py` (`simulate`) returns the headline value. |
| MetricCard | Capital at retirement | §18.2, §18.3 | ✅ | Input echo or calculated value from `simulate`. |
| MetricCard | Total contributed / Total withdrawn / Total growth | §18.2, §18.3 | ✅ | Sums of the monthly schedule, returned by `simulate`. |
| LineChart | Balance over age | §18.2, §18.3 | ✅ | Monthly schedule from the API; the series splits into accumulation and retirement at the retirement age. |
| Warning | Savings already cover the target | §18.2 | ✅ | `C = 0` with the `savings_already_cover_target` warning. |
| Warning | Contribution exceeds the desired income | §18.2 | ✅ | `contribution_exceeds_income` warning. |
| Card | Saved scenarios | Not defined — input storage | ✅ | `GET/POST/PUT/DELETE /retirement/scenarios`; inputs only, results recomputed. |

---

## Asset Analysis (`/asset-analysis`)

Implemented. The universe is every stock market asset, held or watched. Other
types are excluded. Amounts stay in the asset's native currency. See `doc/plans/asset_analysis.md` and UC-64 to UC-66.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Summary card | Stocks / Analysed | Counts, not a calculation | ✅ | `services/analysis_svc.py` (`list_analysis`) counts. |
| Summary card | Below fair value | §19.2 | ✅ | Items with a positive margin of safety. |
| Summary card | Average score | §19.3 | ✅ | Mean checklist score over analysed stocks, scaled to 8. |
| Table column | Price / Fair value / Margin | §19.2 | ✅ | Latest `prices` row and the Graham estimate; a warning marker when the inputs are flagged. |
| Table column | P/E, ROE | §19.3 | ✅ | `info` ratios. |
| Table column | Score / Verdict | §19.3 | ✅ | Eight-criterion score and verdict. |
| Table column | Trend | §19.4 | ✅ | Overall business trend. |
| Detail | Fundamentals grid | §19.1–§19.3 | ✅ | Cached `info` and annual statements. |
| Detail | Fair-value card | §19.2 | ✅ | Graham estimate with EPS/growth sources, raw growth and warnings. |
| Detail | Buffett-style checklist | §19.3 | ✅ | Eight criteria with value and pass/fail/unknown. |
| Detail | Five-year trends + sparkline | §19.4 | ✅ | Up to five annual columns per metric. |
| Button | Refresh fundamentals | Not a calculation | ✅ | `POST /market/sync-fundamentals`. |

---

## Screener (`/screener`)

Implemented. Broad, user-imported ticker universes, filtered and sorted in the
browser. Amounts stay in the asset's native currency. See `doc/plans/screener.md`
and UC-67 to UC-70.

| Component | Title / Label | Calculation (`calculations/finance.md`) | Status | Current Implementation |
|-----------|--------------|--------------------------------|--------|----------------------|
| Universe | Imported ticker list | Not a calculation | ✅ | `screener_symbols`, `POST /screener/universes/{universe}/symbols`. |
| Sync | Background refresh | §19 for the per-stock analysis | ✅ | `services/screener_svc.py`; `analysis_svc.analyse_symbol`. |
| Table column | Market and fundamentals | §19.1, §20 | ✅ | Price, 1-year price return, market cap, beta, D/E, ROE, ROIC, revenue growth, op margin, net margin, FCF margin, dividend yield, earnings growth. |
| Table column | Valuation | §19.2, §20 | ✅ | P/E, forward P/E, PEG, fair value, margin of safety. |
| Table column | Analysts | §20 | ✅ | Recommendation, target %, risk (`info.overallRisk`, 1–10). |
| Table column | Quality rail | §19.3 | ✅ | Eight criterion dots, score and verdict per row. |
| Table column | Trends rail | §19.4 | ✅ | Overall verdict plus five metric verdict bars. |
| Cell color | Green/yellow/red bands | §20 | ✅ | 1D k-means k=3 per numeric column; sign mode for the 1-year price return; categories for recommendation and trend. |
| Filter | Text, numeric range, category | §20 (band inputs) | ✅ | Client-side in `screening.js`. |
| Filter | Quality criteria and trend | §19.3, §19.4 | ✅ | Criteria Any/Pass/Fail plus overall trend. |
| Sort | Layered band/value/category | §20 (band ranks) | ✅ | Ordered layers, nulls last, client-side. |
| Detail | Inline expanded row | §19 | ✅ | Lazy full analysis in `StockAnalysisDetails`; multiple rows open. |

---

## World KPI Layer (backend)

Not a view. The world-KPI normalization step
(`doc/kpis/world_calc.md`) and the named registry/access
(`doc/kpis/world.md`) that the Investment Market Cycle view and the derived
layer read.

| Calculation | Defined in | Status | Current Implementation |
|-------------|------------|--------|----------------------|
| Raw → world KPI (YoY from a level: USA CPI, Japan M2, USA M2) | `doc/kpis/world_calc.md` | ✅ | `services/world_kpi_calc.py` (`yoy_from_level`). |
| World KPI access by `(kpi_name, market)` | `doc/kpis/world.md` §2 | ✅ | `services/world_kpi_svc.py` (`world_kpi`, registry). Wired: `policy_rate` (USA, Japan, Spain/Eurozone), `yield_10y` (USA), `inflation_rate` (USA, Spain/Eurozone), `m2_growth` (USA, Japan, Spain/Eurozone). |

---

## Derived Macro Layer (backend)

Not a view. The derived macro KPIs (`doc/derived/macro.md`) computed from world
KPIs; the Investment Market Cycle view and the state engine read them.

| Calculation | Defined in | Status | Current Implementation |
|-------------|------------|--------|----------------------|
| Trend direction (immediate slope, monthly grid) | `doc/derived/macro.md` §Trend direction | ✅ | `services/derived_kpi_calc.py` (`slope_step`) + `services/derived_kpi_svc.py`. Computable: `policy_rate_trend` (USA, Japan, Spain/Eurozone), `inflation_rate_trend` (USA, Spain/Eurozone), `m2_growth_trend` (USA, Japan, Spain/Eurozone), `real_interest_rate_trend` (USA, Spain/Eurozone), `yield_curve_slope_trend` (USA). |
| Real interest rate (`policy_rate − inflation_rate`) | `doc/derived/macro.md` §Real interest rate | ✅ | `services/derived_kpi_calc.py` (`real_rate`). Computable: `real_interest_rate` (USA, Spain/Eurozone). |
| Yield-curve slope (`yield_10y − policy_rate`) | `doc/derived/macro.md` | ✅ | `services/derived_kpi_calc.py` (`difference`). Computable: `yield_curve_slope` (USA). |
| `yield_curve_slope` (Japan, Spain/Eurozone), Global aggregate | `doc/derived/macro.md` | ⚠️ Deferred | Not computed — inputs not sourced (Japan/EU curve legs, FR/DE/IT legs). |

---

## Summary of Issues

### ❌ Mismatches (require fix)

None — all identified mismatches have been resolved.

### ✅ Fixed

| # | View | Component | Issue | Fix Applied |
|---|------|-----------|-------|-------------|
| 1 | Dashboard | MetricCard "Portfolio Value" | Was showing only asset value, excluding cash. Contradicted Section 5 definition. | Modified `get_dashboard()` to return `total_value + cash` as `total_portfolio_value`. |
| 2 | Entities | LineChart "Historical Value — {Entity}" | Was showing only asset values (quantity × price), excluding cash for the entity. Contradicted Section 4 definition. | Added `get_entity_cash_as_of()` function and modified `get_historical_values()` to include entity cash when `entity_id` is provided. |

### ⚠️ Not Defined in `calculations/finance.md` (require future definition or acceptance as UI-only)

| Category | Components | Notes |
|----------|-----------|-------|
| Raw data listings | Recent Income Transactions, Dividends table, Transactions table, Balance Snapshots table | No aggregation — pure CRUD data display. No calculation definition needed. |
| UI controls | All filters, selects, buttons, badges | Not calculations. No definition needed. |
| Exchange rates | Exchange Rate History chart | Informational display of rate trends. Not used in portfolio calculations. Could be noted in Section 9. |
