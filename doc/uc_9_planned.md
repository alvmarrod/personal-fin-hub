# Tier 9 — Planned

Operations that are designed but not yet implemented. These use cases define the intended modeling for future development.

> **Timezone note**: UC-42 (CSV Import) timestamps must be interpreted in the profile timezone. UC-56 (Fiscal Periods) `start_date`/`end_date` are profile-tz calendar dates. See `doc/timezone_model.md`.

---

## UC-55: Portfolio Rebalancing

**Trigger**: User wants to rebalance their portfolio to match target allocations (desired_weight on portfolio_assets)

**Modeling decision**:

- Rebalancing is a compound operation: sell overweights + buy underweights
- Each leg is an individual transaction (INVESTMENT_SELL or INVESTMENT_BUY)
- The batch is NOT atomic — some legs may succeed while others fail (partial rebalance is acceptable)
- `investment_transaction_category = 'REBALANCE'` marks these transactions for filtering
- Rebalance is a manual operation only — never scheduled. Scheduled investment purchases are always stamped `DCA`.
- Class-level targets (UC-57) are a separate policy layer. This flow still reads the per-asset `desired_weight`.

**Modeling alternatives under consideration**:

- **Option A**: Individual transactions per leg (like batch import). Simple, works with existing analytics. User executes each leg separately.
- **Option B**: Single `POST /transactions/batch` with all legs. Atomic. User sees the full rebalance as one operation.
- **Option C**: Dedicated rebalance endpoint that computes the required trades and executes them. Most automated but most complex.

**Decision pending**: Which option best balances simplicity with user control.

**Currency model**:

- Each leg follows the same currency rules as UC-08/UC-09
- Cross-currency rebalancing (selling USD ETF, buying EUR ETF) involves multiple currencies
- FX rates are per-leg, not shared across the rebalance

**Entities affected**: `transactions` (write × N), `portfolio_assets` (read for desired_weight)

**UI pages**: TBD (likely Portfolio Assets page or dedicated Rebalance page)

## UC-57: Define and track an investment strategy

**Status**: implemented (BE 0.35.0 / FE 0.39.0), including the dashboard Target vs Actual bubble card.

**Trigger**: The user wants a target allocation by policy bucket that can change over time (for example 30% bonds today, 32% next year).

**Modeling decision**:

- Five fixed buckets: Variable income (`VI`), Fixed income (`FI` and its subtypes), Cash (`CASH`, `Monetary`), Real estate (`REIT`), Gold.
- A target set is effective-dated. The target for a date is the newest set that started on or before it (a step function, not interpolation). Future sets wait for their date.
- `Unassigned` exists only at representation time, for classes that map to no bucket. It is not a bucket and cannot be targeted.
- Drift compares the whole portfolio (cash included) with the set in effect today, with a fixed ±5 pp band.
- Automated rebalancing stays in UC-55.

**Entities affected** (planned): `strategy_targets` (write), `portfolio_assets` and cash balances (read).

**API** (planned): `GET/POST /strategy`, `PUT/DELETE /strategy/{effective_from}`.

**UI pages** (planned): `/strategy` under Investments, plus a compact card on the dashboard.

**See**: `doc/plans/investment_strategy.md`.

---

## UC-58: Track debt (payable and receivable)

**Status**: implemented (BE 0.36.0 / FE 0.40.0).

**Trigger**: The user borrows money or lends money and wants to track what remains, the interest, the payments and the final settlement.

**Modeling decision**:

- Two directions: `payable` (the profile owes) and `receivable` (the profile is owed). One model, one page.
- A debt has a mandatory rate schedule (`debt_rates`), even at 0%. Variable-rate debts add effective-dated entries; a review period of 1, 3, 6 or 12 months marks the next reset.
- Day count is selectable per debt: `monthly` (default, matches bank tables), `actual_365`, `actual_360`, `30/360`.
- Installment modes: equal payment (annuity), equal principal, interest-only, manual. On a rate reset the installment is recalculated against the fixed maturity by default.
- A payment is principal + interest + fees + insurance + other. Only principal reduces the outstanding balance. The split is computed (interest first) unless the user enters the exact one; a principal-only flag covers extra payments.
- An optional `debt_plan_entries` table mirrors the lender's amortisation table (paste/CSV import); it pre-fills payments and supplies scheduled amounts.
- Money movement at creation is either a cash movement on one entity pocket (`DEBT_IN` / `DEBT_OUT`) or none. No pocket-to-pocket transfer.
- Outstanding, accrued interest and the projected payoff are calculated on demand, never stored.
- Settlement closes the debt early with a computed payoff; an optional actual amount is stored as `settlement_adjustment`.
- Debt stays outside the investment portfolio and out of net worth; the dashboard shows two separate cards.

**Entities affected** (planned): `debts`, `debt_rates`, `debt_payments`, `debt_plan_entries` (write); `transactions`, `schedules` (write); cash pockets (read).

**API** (planned): `GET/POST /debt`, `GET/PUT/DELETE /debt/{id}`, `POST /debt/{id}/payments`, `POST /debt/{id}/rates`, `POST /debt/{id}/settle`, `GET /debt/summary`.

**UI pages** (planned): `/debt` in a new Tracking sidebar section (with Income), plus two dashboard cards.

**See**: `doc/plans/debt.md`.

---

## UC-42: CSV Import

**Trigger**: User bulk-loads historical transactions from a CSV/Excel file

**Modeling decision**:

- CSV is parsed client-side into a list of transaction objects
- Each row maps to a transaction following the same rules as UC-06 through UC-10
- Validation happens before import: FK checks, balance reconciliation, data format
- Import uses `POST /transactions/batch` (UC-13) for atomic execution

**Modeling alternatives under consideration**:

- **Option A**: Client-side CSV parsing → validation → batch API. Simple, no backend changes needed for parsing.
- **Option B**: Server-side CSV parsing endpoint. More robust validation but adds backend complexity.
- **Option C**: Two-phase import: upload CSV → preview/validate → confirm import. Most user-friendly but most complex.

**Decision pending**: Which option provides the best UX for historical data import.

**Currency model**:

- CSV columns must include: timestamp, type, entity (name or ID), currency, amount
- Optional columns: portfolio_asset (market_code), quantity, unit_price, payment_currency, fx_rate
- Cross-currency transactions in CSV follow the same rules as UC-06-10
- Missing FX rates are auto-resolved from the `currencies` table (if available for that date)

**Constraints**:

- Follows the Tier 5 Reconciliation Model: imported transactions may precede existing snapshots for the same `(entity, cash_pocket)` pair (cash_pocket = `COALESCE(payment_currency, currency)`); cash-impacting rows reconcile via the next snapshot's adjustment (and spends may inject inferred cash)
- Must validate all FK references before import
- Must handle duplicate detection (avoid importing the same transaction twice)

**Entities affected**: `transactions` (write × N)

**UI pages**: TBD (likely Transactions page with import button)

---

## UC-56: Manage Fiscal Rules & Periods

**Trigger**: User selects which fiscal rule governs P&L display conversion over time (e.g., moving from one tax regime to another)

**Modeling decision**:

- Rules are a fixed, code-defined registry (`PnlRule`): `spain`, `japan`, `default` (copy of `spain`), `latest` (legacy), `none` (no rule → converts as `default`). The user never defines formulas — only *assigns* existing rules to time periods.
- A `fiscal_periods` row assigns a `rule_key` to a date range, scoped to a profile. Overlapping periods within a profile are rejected; `end_date` NULL = open-ended.
- The rule applied to an operation is resolved by its **operation date** — the sell date, or the `payment_date` (fallback `timestamp`) for a dividend — (the period containing it) and **frozen at transaction creation** (`transactions.fiscal_rule` snapshot). Editing periods later never recomputes past operations; editing a transaction's own date re-resolves its snapshot.
- No period matches → `fiscal_rule` stays NULL and the read path falls back to the rule inferred from the user's locale (fallback `default`).

**Entities affected**: `fiscal_periods` (write), `transactions` (write, `fiscal_rule` snapshot)

**API**: `GET/POST/PUT/DELETE /fiscal-periods`

**UI pages**: Settings (`/settings`) — "Fiscal Rules" section

**See**: `doc/plans/fiscal_rules_pnl_engine.md` (Phase 2)

---

## UC-48: View Taxable P&L (Tax Page)

**Trigger**: User reviews taxable profit/loss per fiscal year

**Modeling decision**:

- Reuses the fiscal-rule P&L engine: each sell is converted per the rule active at its date (frozen snapshot), and dividends are added as taxable income converted at their payment date.
- The ruleset also defines the **fiscal-year start** used to group items (`spain`/`japan` = natural year in v1).
- `fiscal_exemptions` reduce the taxable amount of linked transactions (rate % exempt, optional fixed allowance, optional cap).

**Entities affected**: `fiscal_periods` (read), `transactions` (read), `fiscal_exemptions` (read)

**API**: `GET /analytics/taxable-pnl?display_currency=&locale=&ruleset=`

**UI pages**: Tax page (`/tax`)

**See**: `doc/plans/tax_page.md`, `calculations/finance.md` §17

---

## UC-49: Manage Tax Bases & Definitions

> **Updated by UC-52**: definitions are tax identities; ruleset/rate/country computations live on `tax_liabilities`, and bases link to a liability.

**Trigger**: User configures a ruleset's annual tax computation (brackets or flat rate) and its per-operation tax/levy definitions (e.g., updating Spain's progressive savings-income bands for a new tax year, or adding Spain's Tasa Tobin)

**Modeling decision**:

- Annual tax computation and per-operation levies are both **data** (not code), replacing the `TaxModel` classes and the `tax_rates` table. See `doc/plans/tax_definitions_engine.md`.
- `tax_bases`: one row per ruleset (+ optional `year_start`), declares `computation` (`progressive` or `flat`) and, for flat, the rate directly. `tax_base_categories` declares which income categories (`capital_gains`/`dividends`/`interest`) feed it — fixed per ruleset, not year-versioned. `tax_base_rates` holds bracket rows, only when `computation = 'progressive'`.
- `tax_definitions`: per-operation taxes/levies (Tasa Tobin, foreign withholding, local tax), each with a stable `slug`, an optional `ruleset_key` (NULL = generic, e.g. foreign withholding), and a `rate` (NULL/0 = never auto-applies — always user-entered). The applied `transaction_taxes` row records the optional `country_code`; the definition itself is country-agnostic.
- `broker_fee_definitions`: a parallel, ruleset-independent catalog (name only) for naming broker commissions — same CRUD pattern, no formula.
- No profile-level overrides on any of these tables (unlike the old `tax_rates.profile_id`) — a user corrects a specific operation's amount via a confirmed `transaction_taxes` row (UC-50) instead, never the definition's own rate.
- Initial rows seeded per ruleset (Spain `progressive` with its own bracket set, Japan `flat` with its own rate, `default` = copy of Spain) — exact rates/brackets TBD at seeding time, not specified in this document; migration applied (`021_tax_schema_v2`–`023_seed_tax_catalog`).

**Entities affected**: `tax_bases`, `tax_base_categories`, `tax_base_rates`, `tax_definitions`, `broker_fee_definitions` (write)

**API**: `GET/POST/PUT/DELETE /tax-bases`, `/tax-definitions`, `/broker-fee-definitions`

**UI pages**: Settings (`/settings`) — replaces the "Tax Rates" section

**See**: `doc/plans/tax_definitions_engine.md`

---

## UC-50: View Tax Owed (per fiscal year)

**Trigger**: User reviews tax owed per fiscal year, including per-item detail and confirmed-vs-computed resolution

**Modeling decision**:

- Extends UC-48 (Taxable P&L): each fiscal year now includes `tax_owed` (computed from the ruleset's `tax_bases`, §17.9), and `items[]` (per-item detail).
- Tax resolution is now per `tax_definitions`-linked row, not per category: a confirmed `transaction_taxes` row overrides only its own definition's amount (§17.11) — `withholding`/Tasa-Tobin-style rows resolve independently of the item's core computed tax.
- `computation = 'progressive'` rulesets (Spain): gains + dividends + interest share one bracket table (`tax_base_categories`); combined base, taxed per item in chronological bracket order (decision 10).
- `computation = 'flat'` rulesets (Japan): flat rate per category, no combining.
- Items show: kind, instrument, date, taxable_amount, rule, tax_owed, and each linked `tax_definitions` row's own confirmed/computed resolution.
- Year rows are expandable (inline drill-down) to show itemized transactions.

Each item's own `tax_owed` is computed by where it falls chronologically as the year's brackets fill up (decision 10 in `doc/plans/tax_definitions_engine.md`), not by a proportional split. Confirmed taxes are informational and never reduce the computed annual tax; there is no automatic double-taxation relief between countries (decision 8). Manually overriding the final combined `tax_owed` does not apply (decision 9); the user can still correct any individual `transaction_taxes` row, never the combined total directly.

**Entities affected**: `tax_bases` (read), `tax_definitions` (read), `transaction_taxes` (read), `transactions` (read), `fiscal_exemptions` (read)

**API**: `GET /analytics/taxable-pnl` (extended response with `tax_owed`, `items[]`, `combined_base`, `default_ruleset`)

**UI pages**: Tax page (`/tax`) — expandable year rows, tax column with source badges

**See**: `doc/plans/tax_page.md`, `doc/plans/tax_definitions_engine.md`, `calculations/finance.md` §17.9–§17.12

---

## UC-51: Set Profile Default Ruleset

**Trigger**: User overrides the locale-inferred default ruleset for their profile

**Modeling decision**:

- `profiles.default_fiscal_rule TEXT` (nullable): user-override for the default ruleset.
- Null = locale-inferred (existing behavior: `es` → `spain`, `ja` → `japan`, else `default`).
- Non-null = user's explicit choice (e.g., `japan` for a Japanese user living in Spain).
- **Write-time snapshot**: `fiscal_periods` (by date) → `profiles.default_fiscal_rule` → NULL.
- **Read-time effective**: `rule_for_locale` (locale inference). Per-item `fiscal_rule = snapshot or resolved_ruleset`.
- Surfaced in Settings (read + edit) and on the Tax page header.

**Entities affected**: `profiles` (write)

**API**: `GET/PATCH /profiles/{id}` (exposes `default_fiscal_rule`)

**UI pages**: Settings (`/settings`) — default ruleset display/edit; Tax page (`/tax`) — header shows resolved default

**See**: `doc/plans/tax_page.md`, `calculations/finance.md` §17.13

---

## UC-52: Manage Tax Liabilities

**Trigger**: User reviews which tax obligations a ruleset computes, adds a foreign obligation explicitly, or creates a liability from a confirmed tax

**Modeling decision**:

- A ruleset is composed of a P&L conversion rule and fiscal-year start (code) plus zero or more **tax liabilities** (data). A ruleset with no liabilities computes nothing; confirmed taxes still work.
- A `tax_definition` is a tax identity (`slug`, `name`) shared by liability computation and confirmed `transaction_taxes` rows.
- A `tax_liability` binds `ruleset_key + tax_definition_id + country_code + year_start` and is annual (has `tax_bases`), per-operation (`rate`), or manual (neither).
- Computed totals include every computed liability (annual bases + per-operation rates). Computed lines carry `liability_id`, `tax_definition_id` and `country_code`; confirmed matching uses definition + country.
- Foreign-country taxes are confirmed-only definitions with no seeded liability; the app never infers them. Only residence-country/generic liabilities are seeded (`spain_savings`, `japan_capital`, `default_savings`, `spain_itf`).
- No automatic netting or treaty relief; confirmed taxes are informational.
- A confirmed tax line without a linked liability offers **Create liability** (prefilled ruleset, definition, country, fiscal year; reuses an identical liability).

**Entities affected**: `tax_liabilities`, `tax_definitions`, `tax_bases`, `tax_base_categories`, `tax_base_rates` (write); `transaction_taxes` (read)

**API**: `GET/POST/PUT/DELETE /tax-liabilities`; `GET /tax-bases`, `GET /tax-definitions`

**UI pages**: Settings (`/settings`) Tax Liabilities/Definitions/Bases; Tax page (`/tax`) country split and Create liability

**See**: `doc/plans/tax_liabilities.md`, `calculations/finance.md` §17.7–§17.12
