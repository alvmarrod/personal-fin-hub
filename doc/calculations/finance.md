# Finance Calculations Reference

This document describes how financial values are computed throughout the system — portfolio, cash, cost basis, P&L, and tax. It serves as the authoritative reference for implementing or modifying any of this calculation logic.

> **Scope**: this document covers the app's finance calculations (§1–§19). Macro/KPI mathematics lives in `doc/derived/macro.md`; the macro data pipeline is documented under `doc/datasources/` and `doc/kpis/`.
>
> **Timezone note**: All date parameters ("date X") in this document are profile-tz calendar dates, resolved to UTC instants for database queries. The snapshot adjustment is placed at `ts − 1s` (UTC). The injection sentinel (§8) keeps its `23:59:59` placement in the profile timezone before UTC conversion. `now()` is the current UTC instant. See `doc/timezone_model.md`.

---

## Index

- [System Calculations Reference](#system-calculations-reference)
  - [Index](#index)
  - [1. Transaction Types and Cash Impact](#1-transaction-types-and-cash-impact)
  - [2. Cash Balance at Date X](#2-cash-balance-at-date-x)
    - [2.1 Per Entity and Currency](#21-per-entity-and-currency)
    - [2.2 Total Cash at Date X](#22-total-cash-at-date-x)
    - [2.3 Total Cash at Date X in Currency Y](#23-total-cash-at-date-x-in-currency-y)
  - [3. Asset Valuation at Date X](#3-asset-valuation-at-date-x)
    - [3.1 Net Quantity](#31-net-quantity)
    - [3.2 Price Lookup](#32-price-lookup)
    - [3.3 Asset Value](#33-asset-value)
    - [3.4 Manual Tracking Mode](#34-manual-tracking-mode)
  - [4. Holdings by Entity at Date X](#4-holdings-by-entity-at-date-x)
  - [5. Total Portfolio Value at Date X](#5-total-portfolio-value-at-date-x)
  - [6. Total Return](#6-total-return)
  - [7. Allocation Calculations](#7-allocation-calculations)
    - [7.1 By Entity](#71-by-entity)
    - [7.2 By Asset Class](#72-by-asset-class)
  - [8. Balance Snapshots and Adjustment Mechanism](#8-balance-snapshots-and-adjustment-mechanism)
    - [Concept](#concept)
    - [The Reconciliation Model](#the-reconciliation-model)
    - [Every Snapshot Has an Adjustment](#every-snapshot-has-an-adjustment)
    - [Inferred Cash (Injection)](#inferred-cash-injection)
    - [Automatic Recalculation](#automatic-recalculation)
    - [Deleting a Snapshot](#deleting-a-snapshot)
    - [Constraints](#constraints)
  - [9. Currency Conversion](#9-currency-conversion)
  - [10. Cost Basis](#10-cost-basis)
    - [10.1 FIFO Lot Queue at Date X](#101-fifo-lot-queue-at-date-x)
    - [10.2 Cost Basis of a Position at Date X](#102-cost-basis-of-a-position-at-date-x)
  - [11. Realized Gains/Losses](#11-realized-gainslosses)
    - [11.1 Per Sale Transaction](#111-per-sale-transaction)
    - [11.2 Cumulative Realized Gain/Loss at Date X](#112-cumulative-realized-gainloss-at-date-x)
    - [11.3 Realized P&L Percentage](#113-realized-pl-percentage)
  - [12. Unrealized Gains/Losses](#12-unrealized-gainslosses)
    - [12.1 Unrealized P&L Percentage](#121-unrealized-pl-percentage)
  - [13. Per-Asset P&L](#13-per-portfolio-asset-pl)
  - [14. Dividend Yield](#14-dividend-yield)
    - [14.1 Trailing Yield (yield on current value)](#141-trailing-yield-yield-on-current-value)
    - [14.2 Yield on Cost](#142-yield-on-cost)
    - [14.3 Portfolio Dividend Yield (on Invested Historic)](#143-portfolio-dividend-yield-on-invested-historic)
    - [14.4 Per-Asset Yields in Display Currency](#144-per-asset-yields-in-display-currency)
  - [15. Currency Exposure Summary](#15-currency-exposure-summary)
    - [15.1 Cash Exposure per Currency](#151-cash-exposure-per-currency)
    - [15.2 Asset Exposure per Currency](#152-asset-exposure-per-currency)
    - [15.3 Total Exposure per Currency](#153-total-exposure-per-currency)
    - [15.4 Exposure as a Percentage](#154-exposure-as-a-percentage)
  - [16. P&L Display-Currency Conversion (Fiscal Rules)](#16-pl-display-currency-conversion-fiscal-rules)
    - [16.1 Native P&L (rule-independent)](#161-native-pl-rule-independent)
    - [16.2 Rule Set](#162-rule-set)
    - [16.3 Invested Historic (buy-side conversion)](#163-invested-historic-buy-side-conversion)
    - [16.4 Rate Lookup and Fallback](#164-rate-lookup-and-fallback)
  - [17. Taxable P&L and Tax Computation (Tax Page)](#17-taxable-pl-and-tax-computation-tax-page)
    - [17.1 Ruleset extension](#171-ruleset-extension)
    - [17.2 Realized gains](#172-realized-gains)
    - [17.3 Dividends](#173-dividends)
    - [17.4 Exemption](#174-exemption)
    - [17.5 Fiscal-year grouping](#175-fiscal-year-grouping)
    - [17.6 Tax categories](#176-tax-categories)
    - [17.7 Tax model](#177-tax-model)
    - [17.8 Tax rates (data)](#178-tax-rates-data)
    - [17.9 Computed tax](#179-computed-tax)
    - [17.10 Confirmed tax](#1710-confirmed-tax)
    - [17.11 Tax resolution](#1711-tax-resolution)
    - [17.12 Per-item detail](#1712-per-item-detail)
    - [17.13 Profile default ruleset](#1713-profile-default-ruleset)
  - [18. Retirement Simulation](#18-retirement-simulation)
    - [18.1 Conventions](#181-conventions)
    - [18.2 Accumulation](#182-accumulation)
    - [18.3 Retirement](#183-retirement)
    - [18.4 Inversions and modes](#184-inversions-and-modes)
    - [18.5 Zero return](#185-zero-return)
    - [18.6 Worked examples](#186-worked-examples)
    - [18.7 Not included](#187-not-included)
  - [19. Asset Analysis](#19-asset-analysis)
    - [19.1 Data source and units](#191-data-source-and-units)
    - [19.2 Fair value](#192-fair-value)
    - [19.3 Quality checklist](#193-quality-checklist)
    - [19.4 Five-year trends](#194-five-year-trends)
    - [19.5 Not included](#195-not-included)
  - [20. Screener Bands](#20-screener-bands)
    - [20.1 1D k-means](#201-1d-k-means)
    - [20.2 Direction](#202-direction)
    - [20.3 Special modes](#203-special-modes)
  - [Appendix: Calculations Not Currently Defined](#appendix-calculations-not-currently-defined)

---

## 1. Transaction Types and Cash Impact

Every transaction has a type that determines its effect on cash balance.

| Type | Cash Impact | Description |
| ---- | ----------- | ----------- |
| INCOME | Positive | External cash received as income (salary, other, dividends, interest, cashback — see `income_category`) |
| MONEY_OUT | Negative | External cash withdrawal from an entity |
| INVESTMENT_BUY | Negative | Cash spent to acquire assets |
| INVESTMENT_SELL | Positive | Cash received from selling assets |
| TRANSFER_IN | Neutral | Incoming leg of an entity-to-entity transfer; excluded from income/expense sums, adds to the receiving entity's cash balance |
| TRANSFER_OUT | Neutral | Outgoing leg of an entity-to-entity transfer; excluded from income/expense sums, subtracts from the sending entity's cash balance |
| FX_CONVERSION | Split | Converts cash between two pockets of one entity: subtracts `total_value` from `currency` (source) and adds `gross_amount` to `payment_currency` (destination). Never income or expense |
| BALANCE_ADJUSTMENT | Excluded | System-generated reconciliation entry; explicitly filtered out of all cash flow calculations |

Every `INCOME` transaction carries an `income_category` ∈ {salary, other, dividends, interest, cashback}. The category is a strict subclassification of income: dividends are identified by `income_category = 'dividends'` and carry the dividend metadata fields (dividend_type, record_date, payment_date); currency handling for dividends uses the same `currency`/`payment_currency`/`fx_rate` fields as other transaction types (see UC-10 in `doc/uc_2_core_transactions.md`); interest by `income_category = 'interest'`; cashback by `income_category = 'cashback'` (debit card cashback and similar rewards). There is no separate dividend/interest/cashback transaction type.

The canonical cash impact for any transaction on its **cash pocket currency** (`COALESCE(payment_currency, currency)`) is:

- Add `COALESCE(gross_amount, total_value)` if type is `INCOME`, `INVESTMENT_SELL`, or `TRANSFER_IN`.
- Subtract `COALESCE(gross_amount, total_value)` if type is `MONEY_OUT`, `INVESTMENT_BUY`, or `TRANSFER_OUT`.
- Add `total_value` (already signed) if type is `BALANCE_ADJUSTMENT` — an adjustment is a real cash movement; positive adds cash, negative removes it.
- For `FX_CONVERSION`, subtract `total_value` from the `currency` pocket and add `gross_amount` (or `total_value × fx_rate`) to the `payment_currency` pocket.
- No effect for the reserved `TRANSFER` value.

When `payment_currency` differs from `currency` (cross-currency trades), `gross_amount` = `total_value × fx_rate` — the amount in the payment currency. Cash flows into the payment-currency pocket, not the asset-currency pocket. An empty `payment_currency` means the cash stays in the asset `currency` (fallback to `total_value`).

Income/expense analytics (Cash Flow, Income by Source) sum only `INCOME`/`INVESTMENT_SELL` as inflows and `MONEY_OUT`/`INVESTMENT_BUY` as outflows — `TRANSFER_IN`/`TRANSFER_OUT` are never counted as income or expense.

---

## 2. Cash Balance at Date X

### 2.1 Per Entity and Cash Pocket

The cash balance for a specific `entity` and **cash pocket** at a given `date X` is the **actual balance**. A cash pocket is identified by `COALESCE(payment_currency, currency)` — the currency in which the cash actually lands (the payment currency for cross-currency trades, the asset currency otherwise).

```text
actual_balance(X) = base(X) + Σ(transactions t where base(X).timestamp ≤ t.timestamp < X)
```

- `base(X)` is the most recent `balance_snapshot` for this `entity`–`cash_pocket` pair with `timestamp < X`; its `amount` is the base. If no such snapshot exists, `base(X) = 0` and the sum runs from the origin of the pair.
- Every transaction applies its signed cash impact (Section 1) in its cash pocket currency. `BALANCE_ADJUSTMENT` applies its signed `total_value`.
- The reference is always the snapshot **strictly before** `X`. A snapshot dated exactly on `X` therefore anchors dates *after* `X` (its `amount` becomes the base for any later date); it does not retroactively change the balance *at* `X`, which already includes the reconciliation adjustment that lands on it (Section 8).

For reconciliation (Section 8) the system additionally computes the **computed balance**:

```text
computed_balance(X) = actual_balance(X) computed while excluding the snapshot's own BALANCE_ADJUSTMENT
```

This internal quantity differs from `actual_balance` only by the snapshot's own `BALANCE_ADJUSTMENT` (identified via its `balance_snapshot_id`). It is used **only** to derive/refresh adjustments; all read paths (cards, charts, analytics) use `actual_balance`.

### 2.2 Total Cash at Date X

The system-wide cash balance at `date X` is the sum of all per-entity-per-cash-pocket balances (Section 2.1) across all `entity`–`cash_pocket` pairs.

### 2.3 Total Cash at Date X in Currency Y

1. Compute `Total Cash at Date X` (Section 2.2), which is broken down at `entity`–`cash_pocket` level.
2. For each `entity`–`cash_pocket` pair where the cash pocket differs from `currency Y`, apply the exchange rate for `date X - 1`.
   1. Note: `date X - 1` is used because exchange rates are end-of-day closing values.
3. Sum all converted amounts to produce the total in `currency Y`.

---

## 3. Asset Valuation at Date X

### 3.1 Net Quantity

For each portfolio asset, the `net_quantity` held at `date X` is:

1. Sum all `INVESTMENT_BUY` quantities with `timestamp <= date X`.
2. Subtract all `INVESTMENT_SELL` quantities with `timestamp <= date X`.

Only portfolio assets with `net_quantity > 0` are included in valuation.

### 3.2 Price Lookup

The `price_as_of_X` for a portfolio asset at `date X` is determined by the following priority:

1. **Prices table**: The most recent entry in the prices table (looked up by the portfolio asset's `market_code`) with `timestamp <= date X`. If multiple prices exist, the one with the latest timestamp at or before `date X` is selected.
2. **Transaction fallback**: If no price exists in the prices table, fall back to the `unit_price` of the most recent `INVESTMENT_BUY` transaction for that `portfolio_asset_id` with `timestamp <= date X`. This ensures that an asset's value is always reflected from the moment it is purchased, even before market prices are manually entered.
3. **Zero value**: If neither a prices table entry nor a transaction fallback exists, the portfolio asset contributes zero value.

### 3.3 Asset Value

```text
asset_value = net_quantity × price_as_of_X
```text

- `net_quantity`: as defined in Section 3.1
- `price_as_of_X`: as defined in Section 3.2

### 3.4 Manual Tracking Mode

Assets with `tracking_mode = manual` cannot be priced from market data. Instead, the user states the **total position value** at a point in time (UC-45). These values live in the `manual_values` snapshot ledger, keyed by `effective_date` — the manual-mode analog of the `prices` table and of `balance_snapshots`.

- **Current value** = the latest `manual_values.value` for the asset (highest `effective_date`). If the ledger is empty, fall back to the legacy `current_value_manual` column (pre-ledger data).
- **Value at date X** = the `manual_values.value` with the largest `effective_date <= X` (`get_manual_value_as_of`). This applies to historical calculations too — the override is NOT limited to the current point-in-time dashboard.
- Buy/sell activity for the asset is tracked independently in `transactions` (UC-08/UC-09, including DCA contributions). Quantity and cost basis are unaffected by valuations.
- If a manual asset has no valuation as of date X, it contributes nothing to that date (a `price_source` of `manual` with no `price_as_of`).
- `value` is in the asset's native currency (from `market_assets.currency_code`).

The effective date of a valuation is user-selectable (default today), and revaluing on a date that already has a snapshot **replaces** that date's entry (UPSERT on `(portfolio_asset_id, effective_date)`) rather than adding a duplicate.

---

## 4. Holdings by Entity at Date X

A portfolio asset may hold positions at more than one entity. Its value splits across those entities by each entity's own transactions, not by a single primary entity.

The total holding value for a specific `entity` at `date X` is:

```text
entity_holding = cash_component + asset_component
```text

- `cash_component`: sum of cash balances (Section 2.1) across all cash pockets for this `entity` at `date X`.
- `asset_component`: sum over each asset of `entity_asset_value`, where `entity_asset_value = entity_net_quantity × price_as_of_X`. `entity_net_quantity` is the sum of `INVESTMENT_BUY` quantities minus the sum of `INVESTMENT_SELL` quantities for that `(asset, entity)` pair with `timestamp <= date X` (Section 3.1 applied per entity).

This calculation is used by the By Entity allocation chart and the Asset Class × Entity Summary cross-tab table.

---

## 5. Total Portfolio Value at Date X

```text
total_portfolio_value = total_asset_value + total_cash
```text

- `total_asset_value`: sum of `asset_value` (Section 3.3) for all active portfolio assets at `date X`.
- `total_cash`: Total Cash at `date X` (Section 2.2).

This is the value displayed in the Historical Portfolio Value chart on the dashboard.

---

## 6. Total Return

Total return measures the overall gain or loss of the portfolio.

```text
total_return = total_investments_value + total_cash - total_invested
return_pct   = (total_return / total_invested) × 100    [or 0 if total_invested = 0]
```text

- `total_investments_value`: sum of `asset_value` (Section 3.3) for all current investment assets (excludes cash).
- `total_cash`: Total Cash across all entities (Section 2.2).
- `total_invested`: sum of `total_value` for all `INVESTMENT_BUY` transactions (total cost basis).

> ⚠️ Note: `total_investments_value` here refers only to investment assets and explicitly excludes cash. This is distinct from `total_portfolio_value` (Section 5), which includes cash.

**Performance page variant** (`GET /analytics/performance`, display currency): investment-performance focused and computed server-side.

```text
total_return = realized_pl_trading + total_dividends
total_return_pct = total_return / invested_historic × 100    [or 0 if invested_historic = 0]
```

- `realized_pl_trading`: Section 11 (per-entity FIFO buy/sell P&L) converted per sale under its frozen fiscal rule (Section 16.2). Dividends are **not** part of this component.
- `total_dividends`: all-time dividend payments (Section 14.3), each converted at its own payment-date rate.
- `invested_historic`: buy-side cash invested, per-buy purchase-date rates (Section 16.3).

> Unrealized P&L (Section 12) is **not** part of Total Return; it is reported separately as `total_unrealized_pl` and visualized in the Portfolio band. Interest is excluded (cash yield) and reported separately as `total_interest`.

- Interest is deliberately **excluded**: it accrues from holding cash, not from investment decisions.

---

## 7. Allocation Calculations

### 7.1 By Entity

```text
entity_allocation_pct = (entity_holding / sum_of_all_entity_holdings) × 100
```text

- `entity_holding`: as defined in Section 4.
- `sum_of_all_entity_holdings`: sum of `entity_holding` across all entities.

### 7.2 By Asset Class

```text
asset_class_allocation_pct = (asset_class_value / total_portfolio_value) × 100
```text

- `asset_class_value`: sum of `asset_value` (Section 3.3) for all portfolio assets in the class. Cash is treated as its own asset class labeled `CASH`, with value equal to `total_cash` (Section 2.2).
- `total_portfolio_value`: as defined in Section 5.

---

## 8. Balance Snapshots and Adjustment Mechanism

### Concept

Balance snapshots are user-defined anchor points that record a known cash balance for a specific `entity` and **cash pocket** (`COALESCE(payment_currency, currency)`) at a specific moment in time. They are the ground truth for cash: a snapshot's `amount` is the target balance at its `timestamp`, and every `BALANCE_ADJUSTMENT` transaction exists to reconcile the gap between what the recorded transactions imply (`computed_balance`) and that target.

### The Reconciliation Model

For a snapshot `S` with `timestamp = ts` and `amount = target`:

```text
computed = computed_balance(ts)          # Σ transactions in the interval, EXCLUDING S's own adjustment
adjustment = target − computed
actual_balance(ts) = computed + adjustment == target
```

- `computed_balance(ts)` is the balance built from `base(ts)` (the prior snapshot, or 0) plus every transaction in the interval **except** `S`'s own `BALANCE_ADJUSTMENT`. Excluding it is what makes the computation non-circular (otherwise the adjustment would always recompute to 0).
- The adjustment is a single signed `BALANCE_ADJUSTMENT` transaction placed at `ts − 1 second` (UTC) — the last event strictly inside the snapshot's interval — so it is the final event before the anchor and `actual_balance` lands exactly on `target` at the snapshot.
- The snapshot's own adjustment is linked to it via `transactions.balance_snapshot_id = S.id`. Injected (standalone) adjustments leave that column `NULL` and instead attach to the spends they fund via `balance_adjustment_links` (see *Attachment Model* below).

### Every Snapshot Has an Adjustment

When a snapshot is created, the system always ensures its reconciliation adjustment exists:

- **First snapshot** (no prior snapshot for the pair): `computed = Σ` all transactions up to `ts` (from origin), and `adjustment = target − computed`. There is no prior reference to walk from, but the same rule applies — the first snapshot gets its own adjustment exactly like any other.
- **Subsequent snapshot**: `computed` is built from the prior snapshot forward (Section 2.1).

### Inferred Cash (Injection)

A **spend** (`INVESTMENT_BUY`, `MONEY_OUT`, `TRANSFER_OUT`) that would otherwise be unexplained — typically because no earlier snapshot or income establishes the funds — can be paired with an injected `BALANCE_ADJUSTMENT` immediately before it (at `spend.date − 1 day at 23:59:59` in the profile timezone, converted to UTC; `balance_snapshot_id = NULL`). This records the cash that must have existed to fund the spend without a snapshot anchor. The injection is a real signed cash transaction and is therefore included in `actual_balance`.

**Cash pocket and amount**: the injection targets the spend's **cash pocket** (`COALESCE(payment_currency, currency)`):

- **Same-currency spend** (`payment_currency` is NULL): inject into the `currency` pocket with `total_value` equal to the spend's `total_value`.
- **Cross-currency spend** (`payment_currency` is set): inject into the `payment_currency` pocket with `total_value` equal to `gross_amount` (i.e. `total_value × fx_rate`, the amount in the account currency). The cash is then spent from the payment-currency pocket to fund the asset purchase.

The choice between *inject* and *let the balance change* is offered per spend type; `INVESTMENT_BUY` also converts from the main-currency pocket before injecting, and never leaves its pocket negative:

- **INVESTMENT_BUY** — `debit` (pocket only), `debit_pocket_main` (pocket + main-currency conversion), `inject` (pocket + injection), `inject_pocket_main` (pocket + conversion + injection). A debit mode that cannot cover the amount is rejected (422); `NULL` behaves as `inject_pocket_main`.
- **MONEY_OUT / TRANSFER_OUT** — `debit` (no injection, may go negative) or `inject` (inferred cash in the pocket).

The conversion is a single `FX_CONVERSION` placed at the spend instant, before the buy, and linked to the buy via `transaction_funding_links` with `auto_generated = 1`. Its rate is the one **in force on the buy date**. If no rate exists on or before that date: a buy dated today or yesterday refreshes the pair once, then re-resolves; a past buy, or a failed refresh, uses the latest stored rate and the note flags it. Inflows (`INCOME`, `INVESTMENT_SELL`, `TRANSFER_IN`) always add to the balance; no injection concept.

The chosen handling is **persisted** on the spend as `cash_handling` (`'inject'`, `'debit'`, `'debit_pocket_main'`, `'inject_pocket_main'`; `NULL` = default decided at record time), so every transaction carries a durable record of how its cash impact was reconciled and later passes can honor the original intent instead of re-deriving it.

### Fees and Taxes as Cash Movements

Fees (`transaction_fees`) and taxes (`transaction_taxes`) are real cash-outs, not metadata. Each row moves the balance of its **parent transaction's entity**, charged to that entity's **main pocket**:

```text
fee_cash_out = compute_fee(nature, fixed_amount, percentage, tx.total_value)
target_pair  = (tx.entity_id, entity.main_currency)
balance(main pocket, t) -= Σ converted(fee_cash_out) + Σ converted(tax_amount)   at each tx timestamp
```

- **Amount**: fee amounts follow the exact rules of the Fees page (`FIXED`, `PERCENTAGE`, `BOTH`, `MIN`; the percentage base is the parent transaction's `total_value`). Taxes contribute their `tax_amount`.
- **Pocket**: the entity's `main_currency` (for example, an IBKR account whose broker charges in JPY). A fee recorded in another currency is converted to `main_currency` at the parent transaction's timestamp with the nearest available stored rate at or before that moment. Missing rates surface through the standard missing-rate banner and `rate sync`.
- **Fallback**: an entity without `main_currency` charges fees to the fee's own recorded `(entity_id, currency)` pair without conversion.
- **Every balance view includes this term**: reconciliation walks, cash dashboards, history series, and as-of totals all see the same fee/tax cash-outs. Balance snapshots stay the reference; the fee term simply makes the computed side honest.
- **Inference applies per pocket**: if fee drains alone drive the main pocket negative on an unanchored day, the normal inferred-cash rules produce an adjustment there too (merged per day, attached to the parent spends).

### Attachment Model

Every system-generated `BALANCE_ADJUSTMENT` attaches to exactly one anchor kind:

| Anchor | Where recorded | Cardinality |
|---|---|---|
| Snapshot | `transactions.balance_snapshot_id` | 0..1 |
| Spends it funds | `balance_adjustment_links(balance_adjustment_id, linked_transaction_id)` | 1..N |

- The anchors are **mutually exclusive**: an adjustment attaches either to a snapshot or to one or more same-day spends, never both.
- A single injection may fund several spends recorded on the same day (same `entity`–cash_pocket, where cash_pocket = `COALESCE(payment_currency, currency)`): all of them are linked, and the injection's `total_value` equals the combined shortfall of the linked spends.
- Fee-driven injections on an entity's main pocket link to the parent spends even when the spends are recorded in another currency; deleting a spend removes its fees and its link in one step.
- Manual adjustments carry no attachment on either side.

### Adjustment Lifecycle

- **Edit of an attached spend**: the attached injection is recalculated against the spend's new cash impact — raised if the shortfall grows, lowered if it shrinks. If an unanchored spend becomes unfunded and no injection exists yet, one is created (mirroring record-time behavior); if the spend becomes fully funded, the injection is removed along with its links. Moving a spend to another date, entity, or currency detaches it from the old injection (which is refreshed or removed) and re-attaches/creates at the new slot; changing its type to an inflow removes the attachment entirely.
- **Edit of any other cash-impacting transaction**: the next snapshot's adjustment is refreshed (next section).
- **New spend on a day that already has an injection** (same pair): it is linked to that injection and the amount is merged into it.
- **Deleting a spend**: its link row is removed; if the adjustment's link list empties, the adjustment itself is deleted.
- **Fee or tax edit** (create, update, delete, including full-update fee replacement): the affected pairs re-reconcile — the next snapshot's adjustment per pair, plus any fee-driven injection on the main pocket.
- **Deleting a snapshot**: its attached adjustment is deleted together with it (section below).

### Automatic Recalculation

When any **cash-impacting** transaction is created, updated, or deleted for an `entity`–`cash_pocket` pair, the system recomputes the next snapshot's adjustment (Section 2.1 with the snapshot's own adjustment excluded), keeping its target balance intact; transaction-attached injections follow the *Adjustment Lifecycle* rules above:

```text
adjustment = snapshot.amount − computed_balance(snapshot.timestamp)
```

The recomputed value replaces the snapshot's existing `BALANCE_ADJUSTMENT` (matched via `balance_snapshot_id`). Only the snapshot immediately following the changed transaction needs recomputation: a later snapshot's `computed` starts from the reconciled `amount` of the one before it, which is unchanged.

Notes and similar metadata edits do not move the balance and trigger no reconciliation — they are always permitted, even on transactions dated before the latest snapshot. Fee and tax edits DO move the balance (see *Fees and Taxes as Cash Movements*): they trigger reconciliation of every affected pair.

### Deleting a Snapshot

When a snapshot is deleted, its linked `BALANCE_ADJUSTMENT` (`balance_snapshot_id = S.id`) is also deleted.

### Constraints

- A snapshot cannot be created at a date where transactions already exist at or after that timestamp for the same `entity` and **cash pocket** (`COALESCE(payment_currency, currency)`). This prevents ambiguity about which transactions fall before or after the snapshot anchor.
- A snapshot cannot be created at a date where a recurring schedule starts at or before that date for the same `entity` and **cash pocket**. This prevents future scheduled transactions from conflicting with the snapshot anchor.

> Transactions are **not** required to be dated after the latest snapshot. A transaction (or a cash-impacting edit) at any point in time is reconciled by refreshing the next snapshot's adjustment, or by injecting inferred cash — the old "`timestamp` must be strictly after the latest snapshot" rule is removed.

---

## 9. Currency Conversion

Currency conversion is applied in dashboard aggregation views to enable meaningful comparison of values across different currencies. The following views convert all values to a user-selected display currency:

- **Dashboard metric cards** (Portfolio Value, Cash Balance, Total Invested)
- **Dashboard historical chart** (Historical Portfolio Value)
- **Dashboard allocation charts** (By Entity, By Asset Class)
- **Dashboard cross-tab table** (Asset Class × Entity Summary)

### Conversion Logic

1. Collect all currencies present in holdings and cash balances.
2. For each currency (except the display currency), fetch the latest exchange rate to the display currency.
3. Multiply each value by its corresponding exchange rate before summing.
4. If no exchange rate is available for a currency, the value is included as-is (no conversion).

### Formula

```text
converted_value = native_value × rate(native_currency → display_currency)
```text

### Notes

- Exchange rates are fetched from the `currencies` table using the latest available rate.
- The system attempts both directions: `native → display` and `display → native` (inverted).
- Cash balances from balance snapshots are properly handled via the snapshot-aware calculation (Section 2).
- Non-dashboard views (e.g., Transactions, Income) do not apply currency conversion and display values in their native currencies.
- **Exception — cash-flow and income ledgers:** these convert each transaction at the exchange rate **on that transaction's date** (previous-close lookup, Section 16.4) instead of the latest rate. Period totals are the sum of those per-date converted amounts, so historical rows are comparable and are not revalued by today's FX. See UC-27 (Cash Flow).
- **Exception — realized P&L and invested historic (Performance page):** these follow the fiscal-rule conversion in Section 16, not the latest-rate rule in this section.

---

## 10. Cost Basis

Cost basis is required by Sections 11, 12, and 13. The system uses the **FIFO (First In, First Out)** method: when units are sold, the cost of the earliest purchased units is consumed first.

FIFO runs **per entity** within each portfolio asset. A portfolio asset maps to one `market_code` and may hold buys at more than one entity (broker). Each entity keeps its own lot queue. A sell consumes lots from the queue of the entity named on that sell only. It never consumes lots bought at another entity. This is a hard rule.

The rule is enforced at write time: a sell whose quantity exceeds what its own entity holds at that timestamp is rejected with `422` before the row is written, and an edit that would make a later sell in the same queue exceed its holding is rejected too. The lot walk in §10.1 therefore never has to repair an over-sale.

### 10.1 FIFO Lot Queue at Date X

For each `(portfolio asset, entity)` pair, the FIFO lot queue is an ordered list of remaining purchase lots, computed by walking all `INVESTMENT_BUY` and `INVESTMENT_SELL` transactions of that pair with `timestamp <= date X` in chronological order:

1. Start with an empty `lot_queue` (ordered list of `{ quantity, unit_cost, buy_date }` pairs) per `(portfolio asset, entity)`.
2. For each `INVESTMENT_BUY` transaction:
   1. Append `{ quantity: transaction.quantity, unit_cost: transaction.total_value / transaction.quantity, buy_date: transaction.timestamp }` to the end of that entity's `lot_queue`.
3. For each `INVESTMENT_SELL` transaction:
   1. Set `remaining_to_consume = transaction.quantity`.
   2. While `remaining_to_consume > 0`, consume from the front of the **same entity's** `lot_queue`:
      1. If `lot_queue.front.quantity <= remaining_to_consume`: remove the front lot entirely and subtract its quantity from `remaining_to_consume`.
      2. Otherwise: reduce `lot_queue.front.quantity` by `remaining_to_consume` and set `remaining_to_consume = 0`.

The resulting per-entity `lot_queue` represents the remaining open lots of that entity at `date X`.

> `buy_date` is retained per lot solely so rule-based display conversion (Section 16) can convert each consumed lot's cost at the rate of its own purchase date. It does not affect native cost basis (Section 10.2).

### 10.2 Cost Basis of a Position at Date X

The cost basis of a portfolio asset is the sum of its entities' remaining lot costs.

```text
cost_basis = Σ over each entity of Σ (lot.quantity × lot.unit_cost) for all lots in that entity's lot_queue
```text

- `lot_queue`: the per-`(portfolio asset, entity)` queue defined in Section 10.1 at `date X`.

---

## 11. Realized Gains/Losses

Realized gain/loss is the profit or loss locked in by `INVESTMENT_SELL` transactions, relative to the FIFO cost of the specific lots consumed by each sale (Section 10.1).

> The FIFO walk (Sections 10.1/11.1) processes **all** buy/sell transactions regardless of `portfolio_assets.is_active`: sells of deactivated ("closed") assets keep contributing to historical P&L. Only current-state views (holdings, valuation, allocation) exclude inactive assets.

### 11.1 Per Sale Transaction

For each `INVESTMENT_SELL` transaction at timestamp `T`, the realized gain is computed by consuming lots from the **selling entity's** FIFO queue as it stood just before `T`:

1. Compute the selling entity's `lot_queue` (Section 10.1) using all transactions of that `(portfolio asset, entity)` with `timestamp < T`.
2. Set `remaining_to_consume = transaction.quantity`, `cost_of_sold_units = 0`.
3. Consume from the front of the selling entity's `lot_queue` until `remaining_to_consume = 0`:
   1. `consumed = min(lot_queue.front.quantity, remaining_to_consume)`
   2. `cost_of_sold_units += consumed × lot_queue.front.unit_cost`
   3. Reduce `lot_queue.front.quantity` by `consumed` (remove lot if fully consumed).
   4. `remaining_to_consume -= consumed`

```text
realized_gain_per_sale = proceeds - cost_of_sold_units
```text

- `proceeds`: `transaction.total_value` for this `INVESTMENT_SELL`.

### 11.2 Cumulative Realized Gain/Loss at Date X

```text
total_realized_gain = sum of realized_gain_per_sale for all INVESTMENT_SELL transactions with timestamp <= date X
```

### 11.3 Realized P&L Percentage

Realized P&L as a percentage of the cost basis of the **sold** units — the strict analog of Section 12.1, which divides by the cost basis of held shares:

```text
realized_pl_pct = total_realized_gain / sold_cost_basis × 100    [0 if sold_cost_basis = 0]
```

- `total_realized_gain`: as defined in Section 11.2.
- `sold_cost_basis`: Σ over all sells of the cost of the lots each sale consumed (Section 11.1).

In display currency, both numerator and denominator convert under the same per-sale fiscal rule (Section 16), so the percentage is conversion-invariant.

---

## 12. Unrealized Gains/Losses

Unrealized gain/loss represents the current paper profit or loss on open positions.

```text
unrealized_gain = asset_value - cost_basis
```

- `asset_value`: as defined in Section 3.3, at the current `date X`.
- `cost_basis`: as defined in Section 10.2, at `date X`.

Only portfolio assets with `net_quantity > 0` have an unrealized gain/loss.

### 12.1 Unrealized P&L Percentage

```text
unrealized_pl_pct = total_unrealized_gain / total_cost_basis × 100    [0 if total_cost_basis = 0]
```

- `total_unrealized_gain`: Σ of Section 12 across open positions.
- `total_cost_basis`: Σ of Section 10.2 across the same open positions (FIFO remaining-lot cost).

---

## 13. Per Portfolio Asset P&L

Per-portfolio-asset P&L combines all sources of profit and loss for a single portfolio asset.

```text
total_pnl = unrealized_gain + total_realized_gain
```text

- `unrealized_gain`: as defined in Section 12.
- `total_realized_gain`: as defined in Section 11.2.

> `total_pnl` aggregates across all entities of the asset: unrealized gain uses the asset-level cost basis (Section 10.2), and realized gain sums the per-entity FIFO sales (Section 11.2).

> Note: Dividends received from an asset are not included here by default, as they are already reflected in the cash balance. If a dividend-inclusive P&L view is needed, add the sum of `total_value` for all transactions linked to this asset with `income_category = 'dividends'`.

---

## 14. Dividend Yield

Two yield definitions are supported, applicable per asset at `date X`.

### 14.1 Trailing Yield (yield on current value)

```text
trailing_yield = total_dividends_received / asset_value × 100
```text

- `total_dividends_received`: sum of `total_value` for all transactions linked to this asset with `income_category = 'dividends'` and `timestamp <= date X`.
- `asset_value`: as defined in Section 3.3.

### 14.2 Yield on Cost

```text
yield_on_cost = total_dividends_received / total_invested_in_asset × 100
```

- `total_dividends_received`: same as Section 14.1.
- `total_invested_in_asset`: sum of `total_value` for all `INVESTMENT_BUY` transactions for this asset with `timestamp <= date X`.

### 14.3 Portfolio Dividend Yield (on Invested Historic)

Portfolio-level yield used by the performance page (all-time, display currency):

```text
dividend_yield_pct = total_dividends / invested_historic × 100    [or 0 if invested_historic = 0]
```

- `total_dividends`: Σ of `total_value` over all `INCOME` transactions with `income_category = 'dividends'`, each converted to the display currency at its own payment-date rate (fallbacks reported per Section 16.4, scope `dividends`).
- `invested_historic`: as defined in Section 16.3.

The sibling metric `total_interest` sums `income_category = 'interest'` payments with the identical conversion rule (scope `interest`) but is displayed separately and never feeds Total Return or the yields above: interest is earned on cash balances, not on investment decisions.

### 14.4 Per-Asset Yields in Display Currency

Sections 14.1/14.2 are defined natively per asset; when shown in a converted view, numerator and denominator convert under the same rate so the percentage is preserved.

---

## 15. Currency Exposure Summary

The currency exposure summary aggregates the portfolio's value broken down by currency, without conversion. It answers: how much of the portfolio is denominated in each currency?

### 15.1 Cash Exposure per Currency

For each cash pocket present in any `entity`–`cash_pocket` pair:

```text
cash_exposure[cash_pocket] = sum of cash_balance (Section 2.1) across all entities for this cash pocket at date X
```text

### 15.2 Asset Exposure per Currency

Each asset is assumed to be denominated in a single `asset.currency`. For each such currency:

```text
asset_exposure[currency] = sum of asset_value (Section 3.3) for all assets with asset.currency = currency at date X
```text

### 15.3 Total Exposure per Currency

```text
total_exposure[currency] = cash_exposure[currency] + asset_exposure[currency]
```text

### 15.4 Exposure as a Percentage

```text
exposure_pct[currency] = (total_exposure[currency] / sum_of_all_total_exposure) × 100
```text

- `sum_of_all_total_exposure`: sum of `total_exposure[currency]` across all currencies. Note that this sum mixes currencies and is only meaningful as a denominator for percentage allocation, not as an absolute monetary figure.

---

## 16. P&L Display-Currency Conversion (Fiscal Rules)

*Implemented (Phases 1–2 of `doc/plans/fiscal_rules_pnl_engine.md`): true FIFO lots, the `PnlRule` registry, proceeds-currency handling, buy-date invested-historic conversion, rate-fallback flags, and rule assignment over time via `fiscal_periods` with a `transactions.fiscal_rule` snapshot. The rule applied to a sell or a dividend is its frozen snapshot, or the profile's `default_fiscal_rule` when no period covered the operation date (the sell date, or a dividend's `payment_date`, fallback `timestamp`); if the profile default is also unset, the read path infers from the locale (fallback `default`).*

### 16.1 Native P&L (rule-independent)

Every rule consumes the same **native** realized gain per sell (Section 11.1), computed from true FIFO lots:

```text
native_gain = sell_total − cost_basis
```

- `sell_total`: `transaction.total_value` of the `INVESTMENT_SELL`, in the asset's `currency`.
- `cost_basis`: sum of the consumed lots' cost (Section 10.1/11.1), in the asset's `currency`.

Native P&L never depends on the rule — rules only define the display-currency conversion. The realized-gains table therefore always shows native values.

### 16.2 Rule Set

The rule applied to a sell or a dividend is the one active on its **operation date** — the sell date for a sell, or the `payment_date` (fallback `timestamp`) for a dividend — (resolved via `fiscal_periods`, UC-56) and frozen onto the transaction at creation (`transactions.fiscal_rule`). With no period covering the operation date, the snapshot falls back to the profile's `default_fiscal_rule`. When the profile default is also unset, the snapshot is NULL and the read path infers from the locale (`es → spain`, `ja → japan`, else `default`).

| key | Name | Display conversion of a sell at date `T` |
|-----|------|------------------------------------------|
| `spain` | Spain (constant sale-day rate) | `native_gain × rate(asset→display, T)` |
| `japan` | Japan (FX-aware) | `sell_total × rate(asset→display, T) − Σ lot_cost × rate(asset→display, lot.buy_date)` over consumed lots |
| `default` | Default (copy of `spain`) | same as `spain` |
| `latest` | Legacy / current behavior | `native_gain × latest available rate` |
| `none` | No rule | same as `default` (Spain copy) |

When the sell records `payment_currency` + `fx_rate`, proceeds are realized in `payment_currency`:

```text
proceeds = sell_total × fx_rate                    (in payment_currency)
proceeds_in_display = proceeds × rate(payment_currency → display, T)
```

An empty `payment_currency` means proceeds stay in the asset `currency` (converted as in the table above).

**Cash balance note:** the cash balance (Section 2.1) also tracks in `payment_currency` when set — the sell's proceeds increase the `payment_currency` cash pocket, not the asset `currency` pocket. The `gross_amount` field (= `total_value × fx_rate`) is the cash-impacting amount.

### 16.3 Invested Historic (buy-side conversion)

`total_invested_historic` is about invested cash only — it is rule-independent and always buy-date converted:

```text
total_invested_historic = Σ over INVESTMENT_BUY transactions of
    buy_total × rate(buy.currency → display, buy.timestamp)
```

### 16.4 Rate Lookup and Fallback

- Historical rates come from the `currencies` table (Section 9), looked up as of the required date.
- **Previous-close convention**: lookups resolve strictly **on or before** the requested date — never forward (no lookahead bias). A Sunday lookup takes Friday's close.
- Non-trading days (weekends, market holidays) have no stored FX rows by design, so a previous-close resolution is the normal case, not an anomaly. A resolution is only reported as a fallback when it is **stale: at least two business days old** (`business_days_between(rate_date, reference_date) >= 2`; Saturdays and Sundays do not count toward the gap; there is no holiday calendar). Example: Friday's close silently serves Saturday, Sunday and Monday lookups; on Tuesday it surfaces as `closest-in-time`.
- If no rate exists at all for a currency, the value is included unconverted (as in Section 9) and flagged.

The same staleness rule drives the "Exchange rates from …" banners on the cash-flow and income pages: `RateMetadata.stale` is computed against the server's current date, so a banner appears only when the latest stored close is genuinely outdated (e.g. the daily rate sync has been failing for two or more business days), never for yesterday's fresh close.

---

## 17. Taxable P&L and Tax Computation (Tax Page)

Phase 3 implemented the taxable P&L view (§17.1–§17.5). Phase 4 extends with tax computation, confirmed-vs-computed resolution, user-editable rates, and per-item drill-down (§17.6–§17.13). See `doc/plans/tax_page.md`.

### 17.1 Ruleset extension

A ruleset now bundles the realized-gains conversion (Section 16.2), a **fiscal-year start** `(month, day)`, and **dividend** treatment. v1 uses the natural year `(1, 1)` for all rulesets; the field is configurable. Dividends are taxable income, not sells, and convert at their `payment_date` (fallback `timestamp`) rate — independent of the sell-conversion rules.

### 17.2 Realized gains

Per sell, the taxable amount is the rule-converted value (Section 16.2) under the sell's frozen `fiscal_rule`, then reduced by any linked exemption (Section 17.4). Losses pass through unchanged. Sells come from the per-entity FIFO walk (Section 11.1): each sell consumes only the lots of its own entity.

### 17.3 Dividends

```text
dividend_taxable = dividend.total_value × rate(dividend.currency → display, payment_date)
```

Using the closest-in-time rate with fallback flags (Section 16.4).

### 17.4 Exemption

A transaction linked to `fiscal_exemption_id` reduces its positive taxable amount `g`:

```text
rate_exempt = g × exemption_rate / 100          (capped by exemption_rate_limit when set)
fixed       = exemption_amount × rate(currency → display, tx date)
taxable     = g − min(g, rate_exempt + fixed)
```

Losses are never reduced by an exemption.

### 17.5 Fiscal-year grouping

Each taxable item is grouped into the fiscal year of the **report ruleset** (the `ruleset` query param, default = locale-derived). A date before the fiscal-year start belongs to the previous fiscal year.

### 17.6 Tax categories

Extensible enum of taxable income types. v1 implements `capital_gains` and `dividends`; `salary`, `interest`, and `other` are reserved for future use.

| Category | Description |
|---|---|
| `capital_gains` | Realized gains from investment sells. |
| `dividends` | Dividend income. |
| `salary` | Reserved: work income (future aggregation). |
| `interest` | Reserved: interest income. |
| `other` | Reserved: catch-all. |

### 17.7 Tax liabilities, definitions and bases

A ruleset is a residence regime composed of a P&L conversion rule and fiscal-year start (code) plus zero or more **tax liabilities** (data). Annual/combined tax computation (Spain's progressive "base del ahorro", Japan's flat rate) and per-operation taxes (Tasa Tobin) are liabilities:

- `tax_definitions`: tax identity (`slug`, `name`), shared by computed and confirmed rows.
- `tax_liabilities`: `ruleset_key`, `tax_definition_id`, `country_code`, `year_start`, optional `rate`; unique per `(ruleset, definition, country, year_start)`.
- `tax_bases`/`tax_base_categories`/`tax_base_rates`: annual computation attached to a liability via `tax_bases.liability_id`.

A liability is annual (has a base), per-operation (`rate`, computed as `rate × item native amount`) or manual (neither; confirmed-only). A ruleset with no liabilities computes nothing; confirmed taxes still work. Foreign-country taxes on assets are not inferred: they stay confirmed-only definitions with no liability. Neither catalog has per-profile overrides — a user corrects one operation's amount via a confirmed `transaction_taxes` row (§17.11). See `doc/plans/tax_liabilities.md`.

v1 rulesets:

| Ruleset | `tax_bases.computation` | Behavior |
|---|---|---|
| `spain`, `default` | `progressive` | Gains + dividends + interest share one progressive bracket table. Combined base = sum of post-exemption category bases. Tax computed per item as the base fills brackets in chronological order (decision 10). |
| `japan`, `latest`, `none` | `flat` | Flat rate per category, no combining. Each category taxed independently. |

### 17.8 Tax bases (data)

`tax_bases`: `liability_id`, `computation` (`progressive`/`flat`), `flat_rate` (only if flat). `tax_base_categories`: `tax_base_id`, `category` — fixed per base, not year-versioned. `tax_base_rates`: `tax_base_id`, `from_amount`, `to_amount`, `rate` — only present when `computation = 'progressive'`.

Seeded liabilities (migration `041_tax_liabilities`):

| Liability | Ruleset | Definition | Country | Computation |
|---|---|---|---|---|
| IRPF sobre el ahorro | `spain` | `spain_savings` | ES | progressive |
| Impuesto de capitales | `japan` | `japan_capital` | JP | flat |
| IRPF sobre el ahorro | `default` | `default_savings` | NULL | progressive |
| Tasa Tobin | `spain` | `spain_itf` | ES | per-operation rate 0.002 |

`foreign_withholding` and `local_tax` are confirmed-only definitions with no liability.

### 17.9 Computed tax

Per fiscal year, the engine:

1. Collects `bases[category]` = post-exemption taxable base (from §17.2–§17.4).
2. Resolves the ruleset's liabilities for the year (latest version per definition + country). Annual liabilities resolve their `tax_bases`, categories and rates; per-operation liabilities use their `rate`.
3. Computes `tax_owed` per annual base computation (below) and per-operation computed tax per item. `total_tax_owed` sums **all** computed liabilities (annual + per-operation).

#### `computation = 'progressive'`

Items (sells, dividends, interest) are ordered by `timestamp` ascending within the fiscal year; each item's own bracket share is computed by where it falls as brackets fill up. Sub-day timestamp resolution makes exact ties practically impossible — no separate tie-break key is needed.

```text
  running_total = 0
  for item in items sorted by timestamp ascending:
      item_tax_owed = apply_progressive(running_total → running_total + item.taxable_amount, tax_base_rates)
      running_total += item.taxable_amount
      # item_tax_owed may span 2+ brackets

  tax_owed[category] = Σ item_tax_owed of that category's items   # bottom-up, not a proportional split
  total_tax           = Σ tax_owed[category]
  total_tax_owed      = total_tax
```

Confirmed taxes are informational and never reduce the computed annual tax. There is no automatic double-taxation relief between countries: a tax paid in one country does not offset the tax owed in another. Manual claims and treaty limits are outside the app. If there are no items, all `tax_owed` are 0. This is computed at read time like the rest of `tax_owed` — nothing is stored or overwritten; a later-inserted past-dated transaction shifts every subsequent item's bracket position on the next read.

Each fiscal year returns `computed_by_country` and `confirmed_by_country`: lists of `{ country_code, total }` in display currency. Computed totals sum every computed liability (annual and per-operation) by the liability's `country_code`; confirmed totals sum applied `transaction_taxes.country_code` rows. `country_code = null` groups rows with no country.

`apply_progressive(range, tax_base_rates)` walks brackets in ascending `from_amount` order: for each bracket, the portion of the range within `[from_amount, to_amount)` is taxed at that bracket's `rate`.

#### `computation = 'flat'`

```text
tax_owed[category] = bases[category] × tax_bases.flat_rate
total_tax_owed     = Σ tax_owed[category]
```

### 17.10 Confirmed tax

Actual tax paid is stored per transaction in `transaction_taxes`, each row linked to a `tax_definitions` row via `tax_definition_id` (replaces the `tax_type` free-text vocabulary — there is no longer a fixed category-mapping table, each `tax_definitions` row carries its own `name`/`ruleset_key`). `country_code` records the country that levied that applied tax; it is nullable because legacy rows did not record it.

`tax_amount` = the user-entered amount, resolved per item per definition + country (§17.11) — not aggregated per category across the fiscal year the way the old `tax_type` vocabulary was. Computed and confirmed rows share the tax definition identity; matching to a liability is derived by ruleset + definition + country and is not stored on the confirmed row.

Overriding the final combined `tax_owed` figure does not apply — see decision 9 in `doc/plans/tax_definitions_engine.md` for the rationale. A confirmed row never changes `total_tax_owed`; it is reported separately as confirmed tax.

### 17.11 Tax resolution

Per definition + country linked to an item — not per item as a whole:

```text
computed  = liability.rate × native_amount, for a resolved per-operation liability, else 0
confirmed = sum of transaction_taxes amounts for this tax_definition_id + country_code, else null
```

Computed lines carry `liability_id`, `tax_definition_id` and `country_code`. A manual definition (`foreign_withholding`, `local_tax`) has no liability and appears only when confirmed.

A confirmed row only ever overrides its own definition's amount. An item subject to two definitions (e.g. foreign withholding + a local levy) resolves each independently — confirming one never affects the other. This mirrors the app's existing auto-derive pattern (`net_amount` derived from `gross_amount × fx_rate`; `total_value` derived from `quantity × unit_price`). One field per definition and country, either entered or derived.

The same definition may be applied twice on one transaction with different countries (ES and JP foreign withholding). Each definition + country pair is its own line; rows with the same pair are summed. Confirmed taxes are reported only — they never feed the computed `tax_owed`.

### 17.12 Per-item detail

The response includes an `items[]` list per fiscal year:

| Field | Type | Description |
|---|---|---|
| `transaction_id` | int | FK to `transactions`. |
| `market_code` / `ticker` / `name` | string or null | Asset identifiers. |
| `category` | `"capital_gains"` or `"dividends"` | Transaction type. |
| `date` | date | Sell date or dividend payment date. |
| `native_amount` | float | Gross amount in the item's native currency (sale: `sell_total − cost_basis`; dividend: `total_value`). |
| `display_amount` | float | Plain FX conversion of `native_amount` at the transaction date (§16.4) — rule-independent and pre-exemption. |
| `taxable_amount` | float | Rule-converted (§16.2) then exemption-reduced (§17.4) taxable base in display currency. |
| `tax_owed` | float or null | This item's own bracket-attributed core tax (decision 10; null if no rates configured). Distinct from any `tax_definitions`-linked tax in `taxes` below. |
| `fiscal_rule` | string or null | The rule applied to this row: the transaction's frozen `fiscal_rule` snapshot (fallback resolved ruleset) — frozen at creation for both sells (by sell date) and dividends (by `payment_date`, fallback `timestamp`). |
| `tax_policy` | string or null | Linked exemption's `exemption_type` (fallback `description`), e.g. `NISA`; null when no exemption is linked. |
| `currency` | string | Native currency of the item. |
| `taxes` | list of objects | Per-`tax_definitions` breakdown — see below. |

`display_amount` and `taxable_amount` differ only through the ruleset conversion (§16.2) and any exemption (§17.4); for the Spain rule they coincide unless an exemption applies.

**`taxes[]` entries** — one per applicable `tax_definitions` row:

| Field | Type | Description |
|---|---|---|
| `tax_definition_id` | int | FK to `tax_definitions`. |
| `liability_id` | int or null | Liability that produced/matched this line, null for a manual confirmed-only definition. |
| `slug` | string | `tax_definitions.slug`. |
| `name` | string | `tax_definitions.name`. |
| `country_code` | string or null | Country of the resolved liability or the applied `transaction_taxes.country_code`. |
| `computed` | float | `rate × native_amount` if the definition's `rate` is set and it applies to this item's ruleset (generic or matching `ruleset_key`); always `0` for a naive (`rate` NULL/0) definition. |
| `confirmed` | float or null | Matching `transaction_taxes` amount for this definition on this transaction, null if none entered. |

A definition + country is included in `taxes` when it has a computed per-operation liability or a confirmed row on this item. Manual definitions appear only when confirmed. `computed` and `confirmed` resolve independently per §17.11: an item can have one entry fully computed, another fully confirmed, and a third with both values present. Annual base tax is attributed to the item via `tax_owed` (sum of annual liabilities), not per-definition lines.

Items are sorted by date within each fiscal year.

### 17.13 Profile default ruleset

`profiles.default_fiscal_rule` (nullable) participates in the **write-time snapshot** for new sells and dividends, and is surfaced (read + edit) in Settings and on the Tax page header.

**Write-time snapshot** (at transaction creation):

1. `fiscal_periods` containing the operation date (sell date for `INVESTMENT_SELL`; `payment_date`, fallback `timestamp`, for a dividend `INCOME` transaction) → period's `rule_key`.
2. `profiles.default_fiscal_rule` (if set).
3. Otherwise NULL (the read path infers from locale).

**Read-time effective ruleset** (when computing P&L):
The profile default does **not** override the `ruleset` request parameter. The effective ruleset resolves via `rule_for_locale` (`es → spain`, `ja → japan`, else `default`). Per-item `fiscal_rule = transaction.fiscal_rule or resolved_ruleset` (for both sells and dividends), so existing snapshots are never overwritten. The extended response echoes the profile default as `default_ruleset` for display; it does not participate in the computation.

---

## 18. Retirement Simulation

The `/retirement` view answers four planning questions with one engine. The
calculation is pure: it reads no portfolio data and writes no transactions.
`doc/plans/retirement.md` defines the modes, the API, the saved scenarios and the
view.

### 18.1 Conventions

- All amounts are in **today's money**. The annual return is a **real return**,
  above inflation. The engine does not model inflation.
- One annual return applies to both phases.
- Compounding is monthly. The monthly rate is `i = (1 + r)^(1/12) - 1`, where
  `r` is the annual real return as a decimal.
- Cash flows happen at the end of the month. Each month applies growth to the
  opening balance, then adds the contribution or subtracts the withdrawal.
- Contributions and withdrawals are constant in real terms.
- The engine keeps full precision. The UI rounds to two decimals.
- Ages are whole years. The simulation has no dates and no timezone.

| Symbol | Meaning |
|---|---|
| `A` | Current age, in years |
| `R` | Retirement age, in years |
| `L` | Life expectancy (age at death), in years |
| `S0` | Current savings |
| `K` | Capital at retirement |
| `C` | Monthly contribution in the accumulation phase |
| `W` | Monthly income in the retirement phase |
| `r` | Annual real return, as a decimal |
| `i` | Monthly rate |
| `n` | Months in the accumulation phase |
| `m` | Months in the retirement phase |

### 18.2 Accumulation

The accumulation phase runs from the current age to the retirement age:

```text
n = (R - A) * 12
K = S0 * (1 + i)^n + C * (((1 + i)^n - 1) / i)
```

The contribution that reaches `K` is:

```text
C = (K - S0 * (1 + i)^n) * i / ((1 + i)^n - 1)
```

`C` is clamped at 0. If `S0 * (1 + i)^n >= K`, the current savings already reach
the target and the result is `C = 0`.

### 18.3 Retirement

The retirement phase runs from the retirement age to the life expectancy:

```text
m = (L - R) * 12
W = K * i / (1 - (1 + i)^-m)
```

The capital that funds a given monthly income is:

```text
K = W * (1 - (1 + i)^-m) / i
```

The balance reaches zero at the end of month `m`.

### 18.4 Inversions and modes

| Mode | Formula | Result |
|---|---|---|
| `income_from_capital` | `W = K * i / (1 - (1 + i)^-m)` | Monthly income |
| `capital_for_income` | `K = W * (1 - (1 + i)^-m) / i` | Capital at retirement |
| `save_to_capital` | `C = (K - S0 * (1 + i)^n) * i / ((1 + i)^n - 1)` | Monthly contribution |
| `save_to_income` | `K` from `capital_for_income`, then `C` from `save_to_capital` | Capital and monthly contribution |

### 18.5 Zero return

A 0% annual return means the money is saved, not invested. `i = 0`, so the
formulas reduce to:

```text
K = S0 + C * n
C = (K - S0) / n
W = K / m
K = W * m
```

The engine uses these forms directly when `r = 0` to avoid a division by zero.

### 18.6 Worked examples

| Mode | Inputs | Result |
|---|---|---|
| `income_from_capital` | K = 500,000; R = 67; L = 90; r = 4% | W = **2,754.40/month** |
| `capital_for_income` | W = 2,500; R = 67; L = 90; r = 4% | K = **453,818.65** |
| `save_to_capital` | A = 35; R = 67; S0 = 50,000; K = 500,000; r = 5% | C = **283.25/month** |
| `save_to_income` | A = 35; R = 67; L = 90; S0 = 50,000; W = 2,500; r = 5% | K = **413,848.92**; C = **190.02/month** |
| `income_from_capital` | K = 500,000; R = 67; L = 90; r = 0% | W = **1,811.59/month** |

### 18.7 Not included

- Inflation and nominal values.
- Taxes, fees and other costs.
- Pension, social security and other retirement income.
- Sequence-of-returns risk, Monte Carlo and historical return sequences.
- An inheritance target at the end of the horizon.
- Separate accumulation and retirement returns.

---

## 19. Asset Analysis

The `/asset-analysis` view analyses the market-asset watchlist. The calculation is
read-only: it uses the cached external payload and the latest stored price. See
`doc/plans/asset_analysis.md` for the universe, API and view.

### 19.1 Data source and units

`GET /symbol/{ticker}` returns `info`, `financials`, `balance_sheet`, `cashflow`
and `dividends` in one payload. The app stores these blocks in
`market_fundamentals` and derives every number below. It does not call the
provider's per-field calculated endpoints.

The annual statements are row-oriented:

```json
{
  "Total Revenue": {"2025-09-30": 154000000, "2024-09-30": 139000000}
}
```

- Fiscal years are sorted ascending. The last up to five columns are used. The
  provider usually returns four annual columns.
- Amounts are in the asset's native currency. The analysis does not apply the
  display currency: converting the price without the EPS would break the
  fair-value comparison.
- Non-finite and missing values are treated as unavailable.

### 19.2 Fair value

The fair value is the **Graham growth formula**. It is a heuristic, not a DCF and
not an industry-standard intrinsic value.

```text
fair_value = eps * (8.5 + 2 * growth * 100)
discount = (fair_value - price) / fair_value
margin_of_safety = discount
```

- **8.5** is Graham's base P/E for a no-growth company. **2g** adds two P/E
  points for each 1% of expected growth.
- Graham's full formula adds `× 4.4 / Y`, where `Y` is the current AAA yield. The
  app uses the simplified version because it has no AAA yield per currency.
- It is not a Buffett formula. Buffett uses owner earnings and DCF.

**Inputs**

- **EPS**: `info.trailingEps` or `info.epsTrailingTwelveMonths`.
- **EPS cross-check**: `implied_eps = price / trailingPE`. If they differ by more
  than 25%, use the implied EPS and flag `eps_pe_mismatch`.
- **Growth**: the five-year net income CAGR. Fall back to the five-year EPS CAGR
  when positive, then to `info.earningsGrowth`.
- **No growth cap.**
- If growth is greater than `2.0`, treat it as a percentage and divide by 100.
  Flag `growth_normalized`.
- If EPS or growth is unavailable, the fair value is unavailable.
- A zero or negative growth rate is unavailable. The detail shows the rejected
  value and its source with a "positive growth required" warning. The `8.5 + 2g`
  factor reaches zero at −4.25%.
- If `fair_value / price` is above 3 or below 0.33, flag `fair_value_outlier` and
  mark the margin-of-safety criterion unknown. The value stays visible.
- `price` is the latest stored price. `info.currentPrice` is the fallback.
- The analyst target is a separate reference and is not the fair value.

**Worked example**: EPS 5, five-year net income CAGR 15%, price 120.

```text
fair_value = 5 * (8.5 + 2 * 0.15 * 100) = 192.50
discount = (192.50 - 120) / 192.50 = 37.7%
```

**8001.T (2026-12-02)**: EPS 140.13, price 2,349.5.

- Five-year net income CAGR 2.4% → **1,862**.
- TTM EPS growth 5.4% → **2,707**.
- Latest quarter growth 32.5% → **10,300**, flagged as an outlier.
- The 5:1 split on 2025-12-29 is already reflected in the current EPS and price.

### 19.3 Quality checklist

Eight fixed criteria. A criterion is passed, failed or unknown. Unknown criteria
are excluded from the denominator.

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

`score = passed / available`.

| Score | Verdict |
|---|---|
| >= 75% | Strong |
| >= 60% | Good |
| >= 40% | Fair |
| < 40% | Weak |
| fewer than 4 available | Insufficient |

**Inputs**

- `roe`: `info.returnOnEquity`, fallback net income / equity from the annual
  statements.
- `roic`: NOPAT / invested capital. NOPAT is operating income times
  `(1 - tax rate)`. Invested capital is the `Invested Capital` row, fallback
  `total debt + equity - cash`.
- `debt_to_equity`: `info.debtToEquity` (percent), fallback total debt / equity.
- `profit_margin`: `info.profitMargins` (decimal).
- `free_cashflow`: `info.freeCashflow` or the latest statement.
- `revenue_growth`, `earnings_growth`: `info` decimals.
- `margin_of_safety`: §19.2.
- `forward_pe`: `info.forwardPE`.

The checklist is an educational interpretation of published Buffett criteria. It
is not investment advice.

### 19.4 Five-year trends

Five metrics. FCF is mandatory.

| Metric | Calculation |
|---|---|
| Revenue | `Total Revenue` / `Operating Revenue` |
| Net income | `Net Income` / `Net Income Common Stockholders` / `Net Income Applicable To Common Shares` |
| Free cash flow | `Free Cash Flow`, fallback operating cash flow minus capital expenditure |
| Net margin | net income / revenue |
| ROE | net income / ending equity |

The annual columns are aligned by fiscal date. The balance-sheet date must match
the income-statement date. A missing metric is skipped.

**Growth rates**

```text
cagr = (last / first)^(1 / (n - 1)) - 1
change_pp = last_pct - first_pct
```

**Verdicts**

| Series | Growing / improving | Stable | Declining / deteriorating | Volatile |
|---|---|---|---|---|
| Revenue, net income, FCF | CAGR >= +5% | between -5% and +5% | CAGR <= -5% | sign change or at least two rises and two falls |
| Net margin, ROE | change >= +2 pp | between -2 and +2 pp | change <= -2 pp | at least two rises and two falls |

Fewer than three usable years gives `insufficient`.

**Overall business trend**

- `growing`: revenue, net income and FCF grow.
- `stable`: revenue, net income and FCF are stable, and margins and ROE are
  stable or improving.
- `deteriorating`: revenue, net income or FCF declines, or margins or ROE
  deteriorate.
- `mixed`: the signals disagree.
- `insufficient`: fewer than three usable years for the core metrics.

**Worked example**

| Metric | FY21 | FY22 | FY23 | FY24 | FY25 | Change | Verdict |
|---|---|---|---|---|---|---|---|
| Revenue | 100 | 112 | 126 | 139 | 154 | +11.4% CAGR | Growing |
| Net income | 12 | 14 | 15 | 18 | 21 | +15.0% CAGR | Growing |
| Free cash flow | 9 | 11 | 12 | 15 | 18 | +18.9% CAGR | Growing |
| Net margin | 12.0% | 12.5% | 11.9% | 12.9% | 13.6% | +1.6 pp | Stable |
| ROE | 18.0% | 19.0% | 18.5% | 20.0% | 21.0% | +3.0 pp | Improving |

The overall business trend is `growing`.

### 19.5 Not included

- Whole-market scan.
- ETF, fund and crypto fundamentals.
- Top picks, ranking models or ML.
- Display-currency conversion of per-share values.
- Taxes, fees and portfolio returns.
- Intraday analysis and price prediction.

---

## 20. Screener Bands

The screener colors each numeric column relative to the imported list. The
thresholds are not fixed; they are recomputed from the data on every load, so a
different list or a refreshed dataset can move the colors.

### 20.1 1D k-means

For one column:

1. Take the non-null values of all rows in the list.
2. Sort them.
3. Run deterministic 1D k-means with `k = 3`. The seeds are the values at the
   1/6, 1/2 and 5/6 quantiles; assignment and centroid updates repeat until
   stable (at most 25 iterations).
4. Sort the three centroids. The cut points are the midpoints between adjacent
   centroids: `(c1 + c2) / 2` and `(c2 + c3) / 2` — that is, one midpoint per
   adjacent pair.
5. A value belongs to the low, middle or high group by the number of cuts it
   exceeds.

If the column has fewer than three distinct values, the number of groups shrinks.
If it has one distinct value, there is no band. Nulls are never clustered; they
stay gray.

With two groups the bands are green and red. With three, the middle group is
yellow. The groups are not equal-sized: k-means follows the density of the
values, so an outlier can form its own group. That is intentional; it mirrors
the spreadsheet method this replaces.

### 20.2 Direction

The cluster order is fixed (low, middle, high); the column decides which end is
green.

| Direction | Columns |
|---|---|
| Higher is better | ROE, ROIC, revenue growth, operating margin, net margin, earnings growth, FCF margin, dividend yield, target %, margin of safety, score |
| Lower is better | Debt/equity, P/E, forward P/E, PEG, risk |

Rows with no value are gray and are excluded when a numeric filter is active.

### 20.3 Special modes

- **Sign only** — 1-year price growth: green above 0, red below 0, gray at 0.
- **Category** — recommendation (strong buy/buy green, hold yellow,
  sell/strong sell red); trend (growing/improving green,
  stable/mixed/volatile yellow, declining/deteriorating red).
- **No color** — price, market cap, beta, fair value, sector.

The bands apply to the whole list before filtering, so a filter never
changes the colors of the remaining rows. The row data and the band logic live
in `frontend/src/lib/utils/screening.js`.

---

## Appendix: Calculations Not Currently Defined

The following calculations are common in financial portfolio applications and are not yet specified in this document. They may warrant future definition:

- **Time-weighted return (TWR)** — return metric that neutralizes the effect of cash flows; standard for fund performance comparison.
- **Money-weighted return (IRR)** — return metric that accounts for the timing and size of cash flows; reflects investor experience.
