# Workflow Catalog

## Purpose

Every data mutation and read in the system is described here as a **flow**.
Each flow specifies its trigger, preconditions, sequence (tables affected and order),
postconditions, and integrity rules. Complex multi-table operations are broken into
ordered steps to make atomicity and failure modes visible.

This document is the single source of truth for verifying data integrity across
the application. If a UI action, API call, or scheduled job is not listed here,
it does not exist.

---

## Domain Map

### Entity Relationships

```text
currencies ──┐
             ├──< market_assets.currency_code
             ├──< transactions.currency
             ├──< transactions.payment_currency
             ├──< transaction_fees.currency
             ├──< transaction_taxes.currency
             ├──< schedules.currency
             └──< prices (no FK but logically tied via market_assets)

entities ────┬──< transactions.entity_id
             ├──< portfolio_assets (no direct FK — via transactions)
             ├──< schedules.entity_id
             └──< balance_snapshots.entity_id

market_assets ────< portfolio_assets.market_code
                │  < prices.market_code
                └──< transactions.portfolio_asset_id (via portfolio_assets)

portfolio_assets ──< transactions.portfolio_asset_id

transactions ────< transaction_fees.transaction_id
               │  < transaction_taxes.transaction_id

fiscal_exemptions ──< transactions.fiscal_exemption_id

balance_snapshots
  └── Anchors the cash balance of an (entity, cash_pocket) pair at a point in time.
      Cash pocket = COALESCE(payment_currency, currency). Transactions with
      timestamp <= snapshot.timestamp are excluded from incremental cash
      balance computation for that pair.

schedules
  └── Embeds: total_value, currency, entity_id, type, notes.
      The schedule is self-contained and does not create a template row in
      transactions.
```text

### Table Write Dependencies

| Table | Depends On | Referenced By |
| ----- | ---------- | ------------- |
| `currencies` | nothing | everything |
| `entities` | nothing | transactions, schedules, balance_snapshots |
| `market_assets` | currencies | portfolio_assets, prices |
| `portfolio_assets` | market_assets | transactions |
| `fiscal_exemptions` | nothing | transactions |
| `transactions` | entities, currencies, portfolio_assets (opt), fiscal_exemptions (opt) | transaction_fees, transaction_taxes |
| `transaction_fees` | transactions | nothing |
| `transaction_taxes` | transactions | nothing |
| `schedules` | entities, currencies | nothing |
| `prices` | market_assets | nothing |
| `balance_snapshots` | entities, currencies | nothing |

### Write Ordering Rule

> A table must contain a referenced row **before** the referencing table writes.
> The exception is schedules: they embed their own data and do NOT depend on a
> pre-existing transaction.

---

## Conventions

| Convention | Rule |
| ---------- | ---- |
| **FK validation** | Always performed in the service layer before calling the query layer. The `_resolve_fks()` helper in `transaction_svc` is the canonical pattern. |
| **Atomicity** | Guaranteed by database transactions: a single `commit()` at the end of a multi-step operation, with `rollback()` on any exception. |
| **Soft delete** | Only `entities` (`deleted_at` column). All other tables use hard `DELETE`. |
| **Future-timestamp filter** | Cash-balance analytics apply `WHERE timestamp <= datetime('now')` to exclude template/future transactions. This filter is NOT applied to read-back queries (`GET /transactions`) or to schedule projection — those show all committed data. |
| **Periodicity-to-Cron** | The scheduler converts `PeriodicityType` to APScheduler cron expressions for daily, weekly (same weekday as start), monthly (same day-of-month), quarterly, annually (exact month+day). `ONE_OFF` uses a `DateTrigger`. |
| **Schedule projection** | Occurrences are computed client-side by advancing from `schedule.start_date` at the periodicity interval, excluding the first occurrence (it will be created by the scheduler firing on `start_date`). Only future occurrences (`>= today`) are generated to avoid double-counting with realized transactions. |
| **Delete pre-check** | Before any hard DELETE, the service layer SHALL verify that no FK dependencies exist. The service handles child records (auto-delete if semantically dependent) or returns 409 Conflict with details. DB-level FK constraints are a safety net only, NOT a flow-control mechanism. |

---

## Flow Catalog

---

### 1. Currency

Currencies are pre-seeded at DB init (USD, EUR, JPY). No manual CRUD is exposed via the UI.

#### 1.1 Sync Exchange Rates

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/currencies/sync` (user clicks "Sync Rates" button) |
| **Handler** | `sync_rates()` in `currency_svc` |

### Algorithm

1. Fetch all distinct currency codes from the `currencies` table
2. Generate all unique pair combinations: for N codes, generates N*(N-1)/2 pairs (e.g., EUR/JPY, EUR/USD, JPY/USD)
3. For each pair, construct the Market API symbol: `{CODE}{BASE}=X` (e.g., `EURUSD=X`)
4. Call `MarketAPIClient.get_all(symbol)` to fetch OHLCV history
5. For each date in the history, extract the `Close` value and upsert into `currencies` table
6. Return summary with rates added per pair and any errors

### Dynamic Pair Generation

The sync dynamically generates pairs from all currencies present in the database, not just the pre-seeded ones. If a new currency is added (e.g., GBP), the sync automatically includes pairs like EUR/GBP, JPY/GBP, USD/GBP without code changes.

### Bidirectional Resolution

Currency pairs are stored in a single direction (as returned by the Market API), but can be queried in both directions. The `_resolve_direction()` function checks if the requested pair exists directly; if not, it checks the reverse pair and automatically inverts the rate (`1/rate`). This allows `GET /currencies/rates/EUR/USD` to work even if only `USD/EUR` is stored.

### Postconditions

- Exchange rates are upserted into the `currencies` table
- Each rate row contains: `code`, `base_code`, `rate`, `timestamp`
- The UI reloads holdings and rate chart data after sync

### Integrity

- If the Market API is unavailable, the sync returns an error for that pair but continues with other pairs
- Partial failures are reported in the response (per-pair status)
- Rates are idempotent: re-syncing the same data overwrites existing values (upsert)

```mermaid
sequenceDiagram
    actor Client
    participant Svc as currency_svc
    participant API as MarketAPIClient
    participant DB as currencies

    Client->>Svc: POST /currencies/sync
    Svc->>DB: SELECT DISTINCT code, base_code
    DB-->>Svc: codes[]
    Svc->>Svc: generate all pair combinations
    loop for each pair
        Svc->>API: get_all(symbol)
        alt API success
            API-->>Svc: history{date: {Close: rate}}
            loop for each date
                Svc->>DB: upsert rate (code, base_code, rate, timestamp)
            end
            Svc->>Svc: record success
        else API error
            API-->>Svc: error
            Svc->>Svc: record error, continue
        end
    end
    Svc->>Svc: commit()
    Svc-->>Client: {synced: true, pairs: [...], total_rates: N}
```text

---

#### 1.2 Get Historical Holdings by Currency

| Field | Value |
| ----- | ----- |
| **Trigger** | `GET /api/v1/currencies/holdings?start_date=&end_date=&display_currency=` |
| **Handler** | `get_historical_holdings()` in `currency_svc` |

### Algorithm

For each date in the range (daily resolution):

1. Calculate cash balance per currency from transactions up to that date
2. Calculate investment value per currency from portfolio positions × latest price as of that date
3. Sum cash + investments per currency (raw values)
4. Convert non-display currencies to display currency using exchange rates as of that date

### Currency Conversion

For each date and each non-display currency:

- Look up the exchange rate from the `currencies` table as of that date
- Multiply the raw value by the rate to get the converted value
- If no rate exists for that exact date, use the most recent prior rate

### Response Format

```json
{
  "dates": ["2025-06-01", "2025-06-02", ...],
  "series": [
    {"currency": "EUR", "values": [3300, 3400, ...]},
    {"currency": "JPY", "values": [625, 630, ...]},
    {"currency": "USD", "values": [50000, 51000, ...]}
  ],
  "latest_raw": {"USD": 50000, "EUR": 3000, "JPY": 100000}
}
```text

- `series`: time series with all values converted to `display_currency`
- `latest_raw`: most recent date's per-currency totals in their native currencies (used by the UI metric cards)

---

#### 1.3 Get Exchange Rate Chart Data

| Field | Value |
| ----- | ----- |
| **Trigger** | `GET /api/v1/currencies/rate-chart?base_currency=&start_date=&end_date=` |
| **Handler** | `get_rate_chart_data()` in `currency_svc` |

### Algorithm

1. Fetch all currency codes except `base_currency`
2. For each other code, fetch rate history from the `currencies` table
3. Apply date filtering if `start_date` and `end_date` are provided
4. Apply JPY special handling (see below)
5. Return datasets with axis assignment

### JPY Special Handling

JPY pairs use the right Y-axis and inverted values for readability. The rule:

- If `code == "JPY"`: label as `JPY/{base}`, invert the rate (1/rate), assign to right axis
- If `base_currency == "JPY"`: label as `JPY/{code}`, use rate as-is, assign to right axis
- Otherwise: label as `{code}/{base}`, use rate as-is, assign to left axis

**Rationale**: JPY/USD ≈ 160, while EUR/USD ≈ 1.1. If both are on the same Y-axis, the EUR/USD line would be invisible. By placing JPY on a separate right axis with inverted values (showing "how many JPY per 1 USD"), both lines are readable.

### Response Format

```json
{
  "labels": ["2025-06-01", "2025-06-02", ...],
  "datasets": [
    {"label": "EUR/USD", "data": [1.1, 1.12, ...], "axis": "left", "color": "#4263eb"},
    {"label": "JPY/USD", "data": [160, 158, ...], "axis": "right", "color": "#2f9e44"}
  ]
}
```text

---

### 2. Entity

#### 2.1 Create Entity

`POST /api/v1/entities` → `INSERT INTO entities (name, entity_type, country, description)`

| Integrity | Rule |
| --------- | ---- |
| Uniqueness | Duplicate `(name, entity_type)` for non-deleted rows → 409 |
| `entity_type` | Must be one of `BROKER, BANK, EMPLOYER, EXCHANGE, OTHER` |

#### 2.2 Edit Entity

`PUT /api/v1/entities/{id}` → `UPDATE entities SET ... WHERE id=?`

- 404 if entity does not exist or is soft-deleted.
- 409 if new `(name, entity_type)` conflicts.

#### 2.3 Soft-Delete Entity

`DELETE /api/v1/entities/{id}` → `UPDATE entities SET deleted_at=datetime('now') WHERE id=?`

| Step | Table | SQL |
| ---- | ----- | --- |
| 1 | `transactions` | `SELECT 1 FROM transactions WHERE entity_id=? LIMIT 1` — if found, REJECT (409) |
| 1.5 | `schedules` | `SELECT 1 FROM schedules WHERE entity_id=? LIMIT 1` — if found, REJECT (409) |
| 1.6 | `balance_snapshots` | `SELECT 1 FROM balance_snapshots WHERE entity_id=? LIMIT 1` — if found, REJECT (409) |
| 2 | `entities` | Soft-delete |

### Integrity

- If transactions, schedules, or balance_snapshots reference the entity, deletion is rejected (409).

```mermaid
sequenceDiagram
    actor Client
    participant Svc as entity_svc
    participant DB_tx as transactions
    participant DB_sc as schedules
    participant DB_bs as balance_snapshots
    participant DB_en as entities

    Client->>Svc: DELETE /entities/{id}
    Svc->>DB_tx: SELECT 1 WHERE entity_id=? LIMIT 1
    alt transaction reference found
        DB_tx-->>Svc: row found
        Svc-->>Client: 409 Conflict (referenced by transactions)
    else
        DB_tx-->>Svc: not found
        Svc->>DB_sc: SELECT 1 WHERE entity_id=? LIMIT 1
        alt schedule reference found
            DB_sc-->>Svc: row found
            Svc-->>Client: 409 Conflict (referenced by schedules)
        else
            DB_sc-->>Svc: not found
            Svc->>DB_bs: SELECT 1 WHERE entity_id=? LIMIT 1
            alt balance_snapshot reference found
                DB_bs-->>Svc: row found
                Svc-->>Client: 409 Conflict (referenced by balance_snapshots)
            else
                DB_bs-->>Svc: not found
                Svc->>DB_en: UPDATE SET deleted_at=now() WHERE id=?
                DB_en-->>Svc: ok
                Svc-->>Client: 200 OK
            end
        end
    end
```text

---

### 3. Market Asset

#### 3.1 Create Market Asset

`POST /api/v1/market-assets` → insert into `market_assets`.

- References `currencies(code)`.
- Duplicate `market_code` → 409.
- Unknown `currency_code` → 422.

#### 3.2 Edit / Delete

Standard PUT/DELETE. No soft delete. If `portfolio_assets` references the asset,
DELETE fails at the FK level.

---

### 4. Portfolio Asset

#### 4.1 Add Asset to Portfolio

`POST /api/v1/portfolio-assets` → insert into `portfolio_assets`.

| Field | Source |
| ----- | ------ |
| `market_code` | Must exist in `market_assets` |
| `tracking_mode` | `auto` (default) or `manual` |
| `is_active` | `true` (default) — set to `false` to close a position |
| `layer` | `core`, `reserve`, or `satellite` |
| `dca_status` | `ongoing`, `paused`, or `closed` |

If `tracking_mode = manual`, any provided `current_value_manual` is also recorded into the `manual_values` ledger (effective today) — see UC-45.

A portfolio asset maps to one `market_code`. Its buys and sells may span more
than one entity (broker). Position and cost-basis accounting run per entity
(see §11.10 and `calculations/finance.md` §10); the asset's own row aggregates across
its entities.

### Integrity

- `market_code` FK → `market_assets`.
- Active portfolio assets are the source of truth for holdings analytics.

#### 4.2 Edit / Remove

Standard PUT/DELETE. Hard delete. FK protected by `transactions.portfolio_asset_id`.

When editing a manual-tracked asset, a provided `current_value_manual` is transparently upserted into `manual_values` with the requested `effective_date` (default today) in addition to the column update — see UC-45.

---

### 5. Transaction (Single)

#### 5.1 Create Single Transaction

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/transactions` |
| **Body** | `TransactionCreate` |
| **Scheduling** | Immediate (AddIncomeModal one-time mode, AddAssetModal, manual entry) |

### Preconditions

- `entity_id` exists in `entities` (not soft-deleted).
- `currency` exists in `currencies`.
- `portfolio_asset_id` (if provided) exists in `portfolio_assets`.
- `fiscal_exemption_id` (if provided) exists in `fiscal_exemptions`.
- All payment/dividend currency codes exist.
- No balance-snapshot date restriction: a transaction may be dated at any point in time, including before the latest snapshot for its `(entity_id, cash_pocket)` pair (cash_pocket = `COALESCE(payment_currency, currency)`). A cash-impacting change is reconciled via the Tier 5 Reconciliation Model (a later snapshot's `BALANCE_ADJUSTMENT` is refreshed; a spend may inject inferred cash).

All FK checks are performed by `_resolve_fks()` in `transaction_svc` before INSERT.

### Sequence

| Step | Table | SQL |
| ---- | ----- | --- |
| 1 | — | `_resolve_fks(conn, body)` — validates all FK references |
| 2 | — | Compute `total_value` if not provided: `quantity * unit_price` |
| 3 | `transactions` | `INSERT INTO transactions (...) VALUES (...)` |
| 4 | — | `_recalculate_adjustments(conn, entity_id, currency)` — if a balance snapshot exists for this (entity, cash_pocket) pair, the system finds the next snapshot and updates its BALANCE_ADJUSTMENT transaction amount to maintain the snapshot's target balance |

### Postconditions

- A new row in `transactions`. The transaction appears in:
  - `GET /transactions`
  - `GET /analytics/cash-flow` (if within date range, filtered by `timestamp <= now`)
  - `GET /analytics/income-by-source` (if type is INCOME)
  - Holdings, dividends, P&L queries depending on type
- If a balance snapshot exists for this (entity, cash_pocket) pair, the corresponding BALANCE_ADJUSTMENT transaction is automatically recalculated to maintain the snapshot's target balance. This is a hidden side-effect — the caller does not receive the adjustment transaction in the response.

### Transaction Types and Their Effects

| Type | Effect on Analytics |
| ---- | ------------------- |
| `INCOME` | Increases cash balance, counted as income source (classified by `income_category`) |
| `MONEY_OUT` | Decreases cash balance |
| `INVESTMENT_BUY` | Increases cost basis, decreases cash balance |
| `INVESTMENT_SELL` | Decreases cost basis, increases cash balance, triggers realized P&L in FIFO |
| `TRANSFER_IN` | Neutral — cash-flow neutral incoming transfer leg (adds to receiving entity's balance); created by Transfer flow |
| `TRANSFER_OUT` | Neutral — cash-flow neutral outgoing transfer leg (subtracts from sending entity's balance); created by Transfer flow |
| `BALANCE_ADJUSTMENT` | Included in cash balance (signed `total_value`); excluded from income/expense analytics. System-generated reconciliation entry (linked to its snapshot via `balance_snapshot_id`), or an injected inferred-cash entry (`balance_snapshot_id = NULL`, attached to the same-day spends it funds via `balance_adjustment_links`) |

### Integrity

- Atomic: single INSERT. No partial state possible.
- `_resolve_fks` fails fast with `FKNotFound` (400) before any write.

---

#### 5.2 Create Full Transaction (with Fees + Taxes)

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/transactions/full` |
| **Body** | `FullTransactionCreate` = `{ transaction: TransactionCreate, fees: [FeeInner], taxes: [TaxInner] }` |

### Sequence

| Step | Table | SQL |
| ---- | ----- | --- |
| 1 | — | `_resolve_fks` for the transaction |
| 2 | `transactions` | INSERT transaction |
| 3 | `transaction_fees` | For each fee: INSERT with `transaction_id = new tx.id` |
| 4 | `transaction_taxes` | For each tax: INSERT with `transaction_id = new tx.id`, `country_code` (nullable) and a non-negative `tax_amount` |
| 5 | — | `commit()` |

### Atomicity

- If any fee or tax INSERT fails, ALL changes are rolled back.
- The response returns the full tree: `{ transaction, fees: [...], taxes: [...] }`.

```mermaid
sequenceDiagram
    actor Client
    participant Svc as transaction_svc
    participant DB_tx as transactions
    participant DB_fe as transaction_fees
    participant DB_ta as transaction_taxes

    Client->>Svc: POST /transactions/full {transaction, fees[], taxes[]}
    Svc->>Svc: _resolve_fks()
    alt FK validation fails
        Svc-->>Client: 400 FKNotFound
    else
        Svc->>DB_tx: INSERT transaction
        DB_tx-->>Svc: tx.id
        loop for each fee
            Svc->>DB_fe: INSERT fee (transaction_id=tx.id)
        end
        loop for each tax
            Svc->>DB_ta: INSERT tax (transaction_id=tx.id)
        end
        alt any INSERT fails
            Svc->>Svc: rollback()
            Svc-->>Client: 500 Error
        else
            Svc->>Svc: commit()
            Svc-->>Client: 201 {transaction, fees, taxes}
        end
    end
```text

---

#### 5.3 Batch Create Transactions

`POST /api/v1/transactions/batch` → atomic bulk INSERT.
Validates: at least one transaction in the batch.

---

#### 5.4 Edit Transaction

`PUT /api/v1/transactions/{tx_id}` → re-runs `_resolve_fks` + UPDATE.

### Postconditions

- The transaction is updated in place.
- If a balance snapshot exists for the transaction's (entity, cash_pocket) pair, the corresponding BALANCE_ADJUSTMENT transaction is automatically recalculated to maintain the snapshot's target balance. (Cash-impacting changes only — editing fees or taxes is cash-impacting on `entities.main_currency` and triggers recalculation of the affected pairs; editing notes is balance-neutral and triggers no recalculation, and is allowed even when the transaction predates the latest snapshot.)

### Integrity

- 404 if `tx_id` not found.
- Changing `entity_id`, `currency`, or `portfolio_asset_id` re-validates FKs.
- Analytics queries (historical, FIFO) may be affected retroactively. FIFO runs per entity: changing a transaction's `entity_id` moves its lots to that entity's queue, which can change cost basis, realized P&L, and taxable P&L.

---

#### 5.5 Delete Transaction

`DELETE /api/v1/transactions/{tx_id}` → hard DELETE.

### Preconditions

- The transaction must exist.

### Sequence

| Step | Table | SQL |
| ---- | ----- | --- |
| 1 | `transaction_fees` | `DELETE FROM transaction_fees WHERE transaction_id = ?` (if any exist) |
| 2 | `transaction_taxes` | `DELETE FROM transaction_taxes WHERE transaction_id = ?` (if any exist) |
| 3 | `transactions` | `DELETE FROM transactions WHERE id = ?` |

### Integrity

- Service deletes child fees/taxes first (they have no independent meaning without the parent transaction).
- Wrapped in an explicit transaction: if any step fails, all roll back.
- 404 if `tx_id` not found.
- If a balance snapshot exists for the transaction's (entity, cash_pocket) pair, the corresponding BALANCE_ADJUSTMENT transaction is automatically recalculated to maintain the snapshot's target balance. (Cash-impacting changes only — editing fees or taxes is cash-impacting on `entities.main_currency` and triggers recalculation of the affected pairs; editing notes is balance-neutral and triggers no recalculation, and is allowed even when the transaction predates the latest snapshot.)

> **Note:** The current code blocks deletion if fees/taxes exist (returns 409) instead of auto-deleting them. This is a known code bug.

```mermaid
sequenceDiagram
    actor Client
    participant Svc as transaction_svc
    participant DB_fe as transaction_fees
    participant DB_ta as transaction_taxes
    participant DB_tx as transactions

    Client->>Svc: DELETE /transactions/{tx_id}
    Svc->>DB_tx: SELECT 1 WHERE id=?
    alt not found
        DB_tx-->>Svc: not found
        Svc-->>Client: 404 Not Found
    else
        DB_tx-->>Svc: found
        Svc->>DB_fe: DELETE WHERE transaction_id=?
        Svc->>DB_ta: DELETE WHERE transaction_id=?
        Svc->>DB_tx: DELETE WHERE id=?
        alt any DELETE fails
            Svc->>Svc: rollback()
            Svc-->>Client: 500 Error
        else
            Svc->>Svc: commit()
            Svc-->>Client: 200 OK
        end
    end
```text

---

#### 5.6 View Transaction Details

`GET /api/v1/transactions/{tx_id}/full`

Returns complete transaction data including associated fees and taxes.

### Response:

```json
{
  "transaction": { ... },
  "fees": [ ... ],
  "taxes": [ ... ]
}
```text

### Use cases:

- View all details of a transaction in read-only mode
- Edit/delete fees and taxes independently via separate modals
- Navigate to edit transaction modal
- Delete transaction with confirmation

### Integrity

- 404 if transaction not found
- Fees and taxes are returned as arrays (empty if none exist)

---

### 6. Transaction Fee & Tax

#### 6.1 Create / List / Edit / Delete

All standard CRUD on `transaction_fees` and `transaction_taxes` tables.

- `GET /transaction-fees?transaction_id=X` filters by transaction.
- `GET /transaction-taxes?transaction_id=X` filters by transaction.
- Hard delete, FK to `transactions(id)`.

**Requirement — Taxes editor availability**: the multi-row `transaction_taxes`
editor must be available for `income_category = 'dividends'` transactions, not only
`INVESTMENT_BUY`/`INVESTMENT_SELL`. UC-10's Constraints section
(`doc/uc_2_core_transactions.md`) assumes a dividend can carry a
`transaction_taxes` row linked to the generic `foreign_withholding`
`tax_definitions` slug — the form-level gate must not prevent that. Each tax row
also selects the country that levied it (from the full ISO list); the country is
optional so legacy rows can load, and the editor warns while it is unset. The
same definition may appear twice with different countries (ES and JP foreign
withholding). Tax amounts are positive only. Every tax definition is selectable
under any ruleset (foreign taxes are confirmed-only); computed estimates come
from ruleset `tax_liabilities` (`doc/plans/tax_liabilities.md`). A confirmed line
without a linked liability can create one from the Tax page.

#### 6.2 Modal editors (Add / Edit Transaction modals)

The modals manage `transaction_fees` and `transaction_taxes` rows through their
respective definition catalogs instead of free text:

- **Fee rows** are available only for `INVESTMENT_BUY`/`INVESTMENT_SELL`.
  Each row picks a `broker_fee_definitions` entry in a dropdown
  (`broker_fee_definition_id`), with `nature`, `fixed_amount`, `percentage`,
  `currency`, and `fee_type` alongside.
- **Tax rows** are available for investments **and** dividends
  (`income_category = 'dividends'`). Each row picks a
  `tax_definitions` entry in a dropdown (`tax_definition_id`) plus an optional
  `tax_rate`, the `tax_amount` (confirmed amount), and `currency`.
- At most one row per definition. A definition already used in a row is
  excluded from the other rows' dropdowns.
- The tax-definition dropdown is filtered to definitions whose `ruleset_key` is
  NULL or matches the fiscal period covering the form date, falling back to the
  active profile's `default_fiscal_rule`, then to no filter (§17.11,
  `doc/calculations/finance.md`). A definition already selected stays available even if
  a ruleset change makes it ineligible.
- Empty catalogs render a hint and disable the "Add Fee"/"Add Tax" buttons —
  no rows can be created until definitions exist in Settings (Phase 5).
- Submitting a transaction with fee or tax rows routes through
  `POST/PUT /transactions/full`; otherwise the plain single-transaction path is
  used.

---

### 7. Transfer

#### 7.1 Transfer Between Entities

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/transfers` |
| **Body** | `TransferCreate` = `{ from_entity_id, to_entity_id, amount, currency, timestamp, notes?, fees? }` |

### Preconditions

- `amount > 0` (validated by model).
- `from_entity_id != to_entity_id` (validated by model).
- Both entities exist.
- Currency exists.

### Sequence

| Step | Table | SQL | Notes |
| ---- | ----- | --- | ----- |
| 1 | `transactions` | INSERT with `type = TRANSFER_OUT`, `entity_id = from_entity_id`, `total_value = amount` | Outgoing leg (type=TRANSFER_OUT determines direction) |
| 2 | `transactions` | INSERT with `type = TRANSFER_IN`, `entity_id = to_entity_id`, `total_value = amount` | Incoming leg (type=TRANSFER_IN determines direction) |
| 3 | `transaction_fees` | For each fee: INSERT with `transaction_id` of the first (outgoing) leg | Fees tied to the OUT leg |
| 4 | — | `commit()` |

### Postconditions

- 2 new rows in `transactions` (one TRANSFER_OUT, one TRANSFER_IN).
- Optional fee rows in `transaction_fees`.
- Cash balance of `from_entity` decreases; `to_entity` increases.
- Transfer legs are excluded from income/expense sums (Cash Flow, Income by Source).

### Integrity

- Atomic: all-or-nothing. If either INSERT fails, rollback.
- The two transactions are independent records (no FK linking them). They are
  logically paired by same `timestamp`, same `amount`, opposite directions.

```mermaid
sequenceDiagram
    actor Client
    participant Svc as transfer_svc
    participant DB_tx as transactions
    participant DB_fe as transaction_fees

    Client->>Svc: POST /transfers {from, to, amount, currency, ts, fees?}
    Svc->>Svc: validate (amount>0, from≠to, entities exist, currency exists)
    alt validation fails
        Svc-->>Client: 400 / 422
    else
        Svc->>DB_tx: INSERT TRANSFER_OUT (from_entity, amount)
        DB_tx-->>Svc: out_tx.id
        Svc->>DB_tx: INSERT TRANSFER_IN (to_entity, amount)
        DB_tx-->>Svc: in_tx.id
        loop for each fee
            Svc->>DB_fe: INSERT fee (transaction_id=out_tx.id)
        end
        alt any INSERT fails
            Svc->>Svc: rollback()
            Svc-->>Client: 500 Error
        else
            Svc->>Svc: commit()
            Svc-->>Client: 201 Created
        end
    end
```text

---

### 8. Schedule (Recurring Operations)

The schedule is self-contained — it embeds the fields needed to create
transactions instead of pointing to a template row in `transactions`.

#### 8.1 Create a Schedule (with Embedded Transaction Data)

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/schedules/full` |
| **Body** | `{ schedule: { description, start_date, end_date?, periodicity_type, custom_cron?, total_value, currency, entity_id, type, income_category?, notes?, ... } }` |
| **Scheduling** | Immediate (AddIncomeModal recurring mode) |

### Preconditions

- `entity_id`, `currency` exist.
- `start_date` is a valid date.
- `periodicity_type` is a valid `PeriodicityType`.
- No balance-snapshot date restriction: a schedule's `start_date` may precede existing snapshots. When the schedule fires, the materialized transaction follows the Tier 5 Reconciliation Model (the spend uses its cash-handling mode — buys fund from pocket, main currency and inferred cash; a later snapshot's adjustment is refreshed).

### Sequence

| Step | Table | SQL | Notes |
| ---- | ----- | --- | ----- |
| 1 | — | Validate FK references (entity, currency) | Same pattern as `_resolve_fks` |
| 2 | `schedules` | `INSERT INTO schedules (description, start_date, end_date, periodicity_type, custom_cron, total_value, currency, entity_id, type, income_category, notes) VALUES (...)` | No transaction created |
| 3 | — | `sync_schedule(schedule_id)` — registers the APScheduler job | Job fires at each occurrence |
| 4 | — | `commit()` | |

### Postconditions

- A new schedule row exists with embedded transaction data.
- **No** template transaction is created in `transactions`.
- APScheduler has a recurring job for the schedule.
- The schedule appears in `GET /schedules`.

### Integrity: No Template Transaction

- The schedule IS the source of truth for the recurring operation.
- When the scheduler fires (8.2), it reads `schedule.total_value`,
  `schedule.entity_id`, `schedule.currency`, etc. and creates a fresh
  transaction row.
- This eliminates double-counting: `transactions` contains only realized
  (materialized) rows.

### Edge Cases

- `ONE_OFF` periodicity: APScheduler fires once on `start_date`.
  The schedule is kept in the DB for history but the APS job auto-removes
  after firing (since there's no end_date check needed — it fires once).
- `CUSTOM` periodicity with missing `custom_cron`: the APS job is not
  registered (the `_make_trigger` function skips it).

```mermaid
sequenceDiagram
    actor Client
    participant Svc as schedule_svc
    participant DB_bs as balance_snapshots
    participant DB_sc as schedules
    participant APS as APScheduler

    Client->>Svc: POST /schedules/full {schedule}
    Svc->>Svc: validate FKs (entity, currency)
    alt FK validation fails
        Svc-->>Client: 400 / 422
    else
        Svc->>DB_bs: SELECT timestamp WHERE entity_id=? AND currency=? ORDER BY timestamp DESC LIMIT 1
        alt snapshot exists AND start_date <= snapshot.timestamp
            DB_bs-->>Svc: snapshot.timestamp
            Svc-->>Client: 409 Conflict (start_date must be after snapshot date)
        else
            Svc->>DB_sc: INSERT schedule (embedded fields, no transaction)
            DB_sc-->>Svc: schedule.id
            Svc->>APS: sync_schedule(schedule.id) — register cron/date job
            Svc->>Svc: commit()
            Svc-->>Client: 201 Created
        end
    end
```text

---

#### 8.2 Materialize a Schedule (Scheduler Fire → New Transaction)

| Field | Value |
| ----- | ----- |
| **Trigger** | APScheduler job fires (at the cron/date trigger) |
| **Handler** | `execute_schedule(schedule_id)` |
| **Scheduling** | Automatic, based on the schedule's periodicity |

### Implementation

| Step | Table | SQL / Logic | Notes |
| ---- | ----- | ----------- | ----- |
| 1 | `schedules` | `SELECT * FROM schedules WHERE id = ?` | Fetch schedule |
| 2 | — | If `schedule.end_date` is set AND today > end_date: call `remove_schedule(id)` and return `None` | Auto-expire |
| 3 | — | Construct a new `TransactionCreate` from the schedule's embedded fields: `type = schedule.type`, `entity_id = schedule.entity_id`, `currency = schedule.currency`, `total_value = schedule.total_value`, `timestamp = datetime.now()`, `income_category = schedule.income_category`, `notes = schedule.notes`. For `INVESTMENT_BUY` materializations, `investment_transaction_category = 'DCA'` is stamped; sells are left without a category (NULL) | Materialize from embedded data |
| 4 | `transactions` | `INSERT INTO transactions (...) VALUES (...)` with `timestamp = datetime.now()` | Only the timestamp changes |
| 5 | — | `commit()` | |

### Postconditions

- A new row in `transactions` with the same amount/entity/currency/type as the
  schedule, with `timestamp = datetime.now()`.
- The schedule remains active (continues to fire next period).

### Atomicity

- On any exception: `conn.rollback()` — no partial transaction created.
- Failed fires are logged via `execute_schedule`'s try/except wrapper.

### Integrity

- No risk of double-counting: the schedule is the single source of truth.
- Each fire produces exactly one transaction row.

```mermaid
sequenceDiagram
    participant APS as APScheduler
    participant Svc as schedule_svc
    participant DB_sc as schedules
    participant DB_tx as transactions

    APS->>Svc: execute_schedule(schedule_id)
    Svc->>DB_sc: SELECT * WHERE id=?
    DB_sc-->>Svc: schedule
    alt end_date set AND today > end_date
        Svc->>APS: remove_schedule(id)
        Svc-->>APS: None (no transaction created)
    else
        Svc->>Svc: construct TransactionCreate from embedded fields
        Svc->>DB_tx: INSERT transaction (timestamp=now())
        alt INSERT fails
            Svc->>Svc: rollback()
            Svc-->>APS: log error
        else
            Svc->>Svc: commit()
            Svc-->>APS: ok
        end
    end
```text

---

#### 8.3 Update / Delete a Schedule

**Update** (`PUT /api/v1/schedules/{id}`)

- Updates the schedule row.
- Calls `sync_schedule(id)` to re-register the APS job with new parameters.
- Changing `total_value`, `entity_id`, `currency`, `type`, or `notes` affects
  ALL future materializations.

**Delete** (`DELETE /api/v1/schedules/{id}`)

- Hard DELETE from `schedules` table.
- Calls `remove_schedule(id)` to remove the APS job.
- **Does NOT** delete any transactions that were already materialized by the
  schedule (they remain in `transactions` as independent records).

---

#### 8.4 Init Scheduler on App Startup

| Field | Value |
| ----- | ----- |
| **Trigger** | Application startup event in `main.py` |
| **Handler** | `init_scheduler()` |

### Sequence

| Step | Table | SQL |
| ---- | ----- | --- |
| 1 | `schedules` | `SELECT * FROM schedules ORDER BY id` |
| 2 | — | For each schedule: call `_register_job(sched, sch)` which creates an APS job |
| 3 | — | If any jobs registered: `scheduler.start()` |

### Postconditions

- All active schedules have APS jobs.
- The scheduler is running and will fire jobs at their scheduled times.

---

#### 8.5 Project Future Schedule Occurrences Over a Time Range

| Field | Value |
| ----- | ----- |
| **Trigger** | Frontend Income page loads / user changes date range preset |
| **Handler** | Client-side `computeProjected()` in `income/+page.svelte` |
| **Data Source** | `GET /schedules` (all schedules) + `GET /entities` (entity name map) |

### Time Range Presets

| Preset | Start Date | End Date | Description |
| ------ | ---------- | -------- | ----------- |
| `3m` | Today | +3 months | Future 3 months (projections only) |
| `6m` | -3 months | +3 months | 6 months centered on today (past + future) |
| `1y` | Today | +12 months | Future 12 months (projections only) |
| `past` | -12 months | Today | Past 12 months (realized only) |
| `all` | null | null | All available data |
| `custom` | User-defined | User-defined | Custom date range |

**Note:** The `6m` preset is the default and provides a balanced view showing both historical realized income (past 3 months) and projected income (next 3 months).

### Algorithm

```text
For each schedule where type = INCOME:
  1. Advance from schedule.start_date by one periodicity interval
     (skip the first occurrence — it will be created by the scheduler
      firing on start_date).
  2. Continue advancing until >= max(today, range_start).
  3. For each occurrence <= min(schedule.end_date, range_end):
     - Compute the period key (e.g. "2026-07")
     - Resolve income_category from schedule.income_category (fallback: schedule entity EMPLOYER → salary, else other)
     - Add { period, entity_id, entity_name, income_category, total_value } to projected dataset
```text

### Integration with Chart

| Step | Data Source | Merge Logic |
| ---- | ----------- | ----------- |
| 1 | `GET /analytics/income-by-source?start_date=RANGE_START&end_date=RANGE_END` | Real transactions within range |
| 2 | `computeProjected(schedules, entityMap, RANGE_START, RANGE_END)` | Projected occurrences (future only) |
| 3 | Merge into `sourceMap[entity_name][period]` | Real + projected summed per period |
| 4 | Build chart labels from range (or from data if range is unbounded) | Monthly labels |
| 5 | Build datasets: one series per entity_name | Stacked bar chart |

### Double-Counting Prevention

- Projected occurrences start from `advance(start_date, periodicity)` (skip first).
- Only occurrences strictly >= `today` are included (the `effectiveStart` rule).
- This guarantees no overlap with realized transactions (which are created by
  the scheduler fire and thus have `timestamp >= now`).

### Accuracy Note

- Projection assumes the schedule fires on the exact date computed by the
  periodicity formula. In reality, the scheduler fires at the cron trigger time.
  For MONTHLY schedules with `day = start_date.day`, this is exact. For edge
  cases (Jan 31 → Feb 28), the projection approximates.
- The amount projected is `schedule.total_value` — if the user edits the
  schedule, future projections reflect the new amount. Past materialized
  transactions are unaffected.

```mermaid
sequenceDiagram
    actor User
    participant FE as income/+page.svelte
    participant API as Backend API

    User->>FE: load / change date range
    FE->>API: GET /schedules
    API-->>FE: schedules[]
    FE->>API: GET /entities
    API-->>FE: entityMap
    FE->>API: GET /analytics/income-by-source?start=&end=
    API-->>FE: realData[]
    FE->>FE: computeProjected(schedules, entityMap, range)
    note over FE: skip first occurrence per schedule<br/>only include occurrences >= today
    FE->>FE: merge realData + projected into sourceMap
    FE->>FE: build stacked bar chart datasets
    FE-->>User: render chart
```text

---

#### 8.6 Export Income Data (Future Enhancement)

**Status**: Out of MVP scope - planned for future implementation

**Description**: Export income data (transactions, dividends, schedules) to CSV/Excel format for reporting and tax purposes.

**Planned Features**:

- Export filtered data based on current date range preset
- Include both realized and projected income
- Separate sheets/sections for:
  - Income transactions (INCOME, excluding `income_category='dividends'`)
  - Dividend transactions
  - Active schedules
- Currency conversion to display currency option
- Summary statistics (total income by source, by period)

**Technical Considerations**:

- Backend endpoint: `GET /analytics/income/export?format=csv&start_date=&end_date=`
- Frontend: Export button in Income page header
- File naming: `income_export_YYYY-MM-DD.csv`
- Consider pagination for large datasets

**Priority**: Low - to be implemented after MVP completion

---

### 9. Price

#### 9.1 Record a Price

`POST /api/v1/prices` → INSERT into `prices`.

| Field | Source |
| ----- | ------ |
| `market_code` | Must exist in `market_assets` |
| `timestamp` | When the price was observed |
| `price` | The price value |
| `provider` | Optional data source label |

### Postconditions

- Used by analytics (`get_holdings`, `get_historical_values`, `get_dashboard`).
- Latest price per `market_code` is determined by `NOT EXISTS (SELECT 1 FROM prices p2 WHERE p2.market_code = p1.market_code AND p2.timestamp > p1.timestamp)`.

#### 9.2 Edit / Delete

Standard PUT/DELETE. No soft delete.

---

### 10. Fiscal Exemption

#### 10.1 CRUD Exemption Rules

Standard CRUD on `fiscal_exemptions` table. Referenced by
`transactions.fiscal_exemption_id`. Hard delete.

| Field | Meaning |
| ----- | ------- |
| `exemption_type` | User-defined label (e.g., "NISA", "ISA", "401k") |
| `exemption_amount` | Monetary allowance |
| `exemption_rate` | Percentage of income/gains exempted (0-100) |
| `exemption_rate_limit` | Cap on the exemption amount (null = no cap) |

#### 10.2 CRUD Tax Bases & Definitions

Standard CRUD on `tax_bases` (+ `tax_base_categories` + `tax_base_rates`) and
`tax_definitions`. Replaces the old per-ruleset/category/year bracket-only CRUD.
See UC-49, `calculations/finance.md` §17.7–§17.8, `doc/plans/tax_definitions_engine.md`.

| Field (`tax_bases`) | Meaning |
| ----- | ------- |
| `ruleset_key` | PnlRule registry key (`spain`, `japan`, `default`, `latest`, `none`) |
| `computation` | `progressive` or `flat` |
| `flat_rate` | Fraction, only set when `computation = 'flat'` |
| `year_start` | Tax year this base applies to (NULL = default for all years) |

| Field (`tax_base_rates`, only when `computation = 'progressive'`) | Meaning |
| ----- | ------- |
| `from_amount` | Lower bound of bracket |
| `to_amount` | Upper bound (NULL = unbounded top bracket) |
| `rate` | Tax rate as fraction (e.g. 0.19 = 19%) |

| Field (`tax_definitions`) | Meaning |
| ----- | ------- |
| `slug` | Stable identifier for code references (e.g. `foreign_withholding`) |
| `ruleset_key` | NULL = generic, not tied to one country |
| `rate` | NULL/0 = never auto-applies |
| `year_start` | NULL = default for all years |

Validation: `from_amount` must be < `to_amount` when both set; `rate` must be ≥ 0 and ≤ 1. No overlap rejection (unlike fiscal_periods) — multiple brackets are expected for progressive bases. No `profile_id` on any of these tables — per-operation corrections go through the transaction's own confirmed `transaction_taxes` row, not the definition.

#### 10.3 Profile Default Ruleset

Get/set `profiles.default_fiscal_rule` via `GET/PATCH /profiles/{id}`.
See UC-51, `calculations/finance.md` §17.13.

- `default_fiscal_rule = NULL` → the snapshot stays NULL when no period covers the date; the read path infers from the locale (fallback `default`).
- `default_fiscal_rule = 'japan'` → user's explicit override — snapshotted when no period covers the operation date.
- **Write-time snapshot**: `fiscal_periods` (by operation date — sell date, or a dividend's `payment_date` fallback `timestamp`) → `profiles.default_fiscal_rule` → NULL.
- **Read-time effective ruleset**: `rule_for_locale` (locale inference: `es → spain`, `ja → japan`, else `default`). Per-item `fiscal_rule = snapshot or resolved_ruleset`.

#### 10.4 Profile Timezone

Get/set `profiles.timezone` via `GET/PATCH /profiles/{id}`. See `doc/timezone_model.md`.

- `timezone` = IANA identifier (e.g. `Asia/Tokyo`). The profile's current timezone.
- All user-entered dates are interpreted in this zone; all stored UTC timestamps are displayed in this zone.
- Default: browser-detected timezone on first use (`initTimezone` in the frontend).
- Changing the timezone does NOT shift stored timestamps — it changes how they are displayed. The stored UTC instant is the source of truth.
- The frontend reads this from the profile and passes it to `formatTimestamp` for display conversion.

---

### 11. Analytics

All analytics are read-only. They aggregate data from `transactions`,
`portfolio_assets`, `market_assets`, `prices`, and `entities`.

#### 11.0 get_cash_balance()

Internal helper used by 11.1. Computes the net cash position across all entities
as `base + Σ(transactions after the base)`. If a `balance_snapshot` exists for a
given `(entity_id, cash_pocket)` pair, its `amount` is the base and all transactions
from that base onward are accumulated. Cash pocket = `COALESCE(payment_currency, currency)`.
`BALANCE_ADJUSTMENT` applies its signed `total_value` (it is a real cash movement).

### Query logic (per entity_id + cash_pocket pair)

```sql
-- 1. Find the most recent snapshot strictly before now for this pair
SELECT amount, timestamp FROM balance_snapshots
WHERE entity_id = ? AND currency = ?
  AND timestamp < ?
ORDER BY timestamp DESC LIMIT 1
-- → base_amount (default 0 if none), base_timestamp (default epoch if none)

-- 2. Accumulate transactions after the snapshot (BALANCE_ADJUSTMENT is signed cash)
SELECT SUM(
  CASE
    WHEN type IN ('INCOME','INVESTMENT_SELL','TRANSFER_IN') THEN COALESCE(gross_amount, total_value)
    WHEN type IN ('MONEY_OUT','INVESTMENT_BUY','TRANSFER_OUT') THEN -COALESCE(gross_amount, total_value)
    WHEN type = 'BALANCE_ADJUSTMENT' THEN total_value
    ELSE 0
  END
) AS delta
FROM transactions
WHERE entity_id = ?
  AND COALESCE(payment_currency, currency) = ?
  AND timestamp >= base_timestamp
  AND timestamp <= datetime('now')

-- 3. cash_balance = base_amount + delta
```text

```mermaid
sequenceDiagram
    participant Caller
    participant Fn as get_cash_balance()
    participant DB_bs as balance_snapshots
    participant DB_tx as transactions

    Caller->>Fn: get_cash_balance(conn)
    Fn->>DB_bs: SELECT amount, timestamp WHERE entity_id=? AND currency=? ORDER BY timestamp DESC LIMIT 1
    alt snapshot found
        DB_bs-->>Fn: base_amount, base_timestamp
    else
        Fn->>Fn: base_amount=0, base_timestamp=epoch
    end
    Fn->>DB_tx: SELECT SUM(signed total_value) WHERE timestamp > base_timestamp AND timestamp <= now()
    DB_tx-->>Fn: delta
    Fn-->>Caller: cash_balance = base_amount + delta
```text

---

#### 11.1 Dashboard Summary

`GET /api/v1/analytics/dashboard?display_currency=USD`

| Metric | Computation |
| ------ | ----------- |
| `display_currency` | Query parameter (default: USD). All values converted to this currency. |
| `total_portfolio_value` | `sum(asset_value) + total_cash` — all converted to `display_currency` |
| `total_invested` | Sum of `total_cost` from `get_holdings()`, converted to `display_currency` |
| `cash_balance` | `get_cash_balance_by_currency()` — snapshot-aware, all currencies converted to `display_currency` |
| `total_return` | `total_portfolio_value - total_invested` |
| `total_return_pct` | `(total_return / total_invested) * 100` |
| `num_holdings` | Count of active portfolio assets |

### Currency Conversion

All values (holdings and cash) are converted to `display_currency` using latest exchange rates. If no rate exists for a currency, the value is included as-is (no conversion).

```mermaid
sequenceDiagram
    actor Client
    participant Svc as analytics_svc
    participant Holdings as get_holdings()
    participant Cash as get_cash_balance_by_currency()
    participant Rates as get_rate()

    Client->>Svc: GET /analytics/dashboard?display_currency=USD
    Svc->>Holdings: get_holdings(conn)
    Holdings-->>Svc: [{current_value, total_cost, currency_code, ...}]
    Svc->>Cash: get_cash_balance_by_currency(conn)
    Cash-->>Svc: [{currency, balance}]
    Svc->>Rates: Fetch rates for all currencies → display_currency
    Rates-->>Svc: rate_cache
    Svc->>Svc: Convert all values using rate_cache
    Svc->>Svc: total_portfolio_value = sum(converted_asset_value) + sum(converted_cash)
    Svc->>Svc: total_invested = sum(converted_total_cost)
    Svc->>Svc: total_return = total_portfolio_value - total_invested
    Svc->>Svc: total_return_pct = total_return / total_invested * 100
    Svc-->>Client: 200 {display_currency, total_portfolio_value, total_invested, cash_balance, total_return, total_return_pct, num_holdings}
```text

---

#### 11.2 Holdings with P&L

`GET /api/v1/analytics/holdings`

For each active portfolio asset:

- `net_quantity` = bought - sold (from `transactions` grouped by `portfolio_asset_id`)
- `total_cost` = sum of INVESTMENT_BUY total_values
- `avg_cost` = `total_cost / net_quantity`
- `current_value` = `net_quantity * latest_price` (auto mode) or latest `manual_values` entry (manual mode, UC-45 — falls back to `current_value_manual` when the ledger is empty)
- `unrealized_pl` = `current_value - total_cost`
- `weight_pct` = `current_value / total_portfolio_value * 100`

```mermaid
sequenceDiagram
    participant Caller
    participant Fn as get_holdings()
    participant DB_pa as portfolio_assets
    participant DB_tx as transactions
    participant DB_pr as prices
    participant DB_mv as manual_values

    Caller->>Fn: get_holdings(conn)
    Fn->>DB_pa: SELECT active portfolio_assets
    DB_pa-->>Fn: assets[]
    loop for each asset
        Fn->>DB_tx: SELECT qty/cost grouped by portfolio_asset_id
        DB_tx-->>Fn: net_quantity, total_cost
        alt tracking_mode = auto
            Fn->>DB_pr: SELECT latest price WHERE market_code=?
            DB_pr-->>Fn: latest_price
            Fn->>Fn: current_value = net_quantity * latest_price
        else tracking_mode = manual
            Fn->>DB_mv: SELECT latest manual value (highest effective_date)
            DB_mv-->>Fn: value (fallback: current_value_manual)
            Fn->>Fn: current_value = manual value
        end
        Fn->>Fn: avg_cost = total_cost / net_quantity
        Fn->>Fn: unrealized_pl = current_value - total_cost
    end
    Fn->>Fn: weight_pct = current_value / sum(all current_value) * 100
    Fn-->>Caller: holdings[]
```text

---

#### 11.3 Asset Allocation

`GET /api/v1/analytics/allocation?dimension=X&display_currency=USD`

| Dimension | Grouped By |
| --------- | ---------- |
| `layer` | `portfolio_assets.layer` |
| `asset_type` | `market_assets.asset_type` |
| `currency` | `market_assets.currency_code` |
| `asset_class` | `market_assets.asset_class` + `CASH` as its own class |
| `entity` | Per-entity positions (each entity's own transactions) |

### Currency Conversion

When `display_currency` is provided, all values (holdings and cash) are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### CASH Handling (asset_class dimension)

When `dimension=asset_class`, cash balances are added as a separate class labeled `CASH`. The value is the sum of all cash balances (from `get_cash_balance_by_currency()`), converted to `display_currency`.

#### 11.4 Holdings by Entity (Cross-Tab)

`GET /api/v1/analytics/holdings-by-entity?display_currency=USD`

Returns `(entity, asset_class, current_value)` triples. The frontend pivots
this into a matrix: rows = entities, columns = asset classes. An asset held at
more than one entity contributes a value per entity (per-entity positions), not
a single primary-entity value.

### Currency Conversion

When `display_currency` is provided, all values (holdings and cash) are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### CASH Rows

Cash balances are included as rows with `asset_class = "CASH"`. The value is the cash balance for that entity, converted to `display_currency`.

#### 11.5 Cash Flow

`GET /api/v1/analytics/cash-flow?group_by=month&start_date=&end_date=&display_currency=USD`

Groups `transactions` by period expression + type + currency + category.

- `total_in` = INCOME + INVESTMENT_SELL
- `total_out` = MONEY_OUT + INVESTMENT_BUY
- `net` = total_in - total_out
- Each line carries `category`: `income_category` for INCOME, `investment_transaction_category` for INVESTMENT_BUY/INVESTMENT_SELL, NULL for MONEY_OUT and excluded types

### Currency Conversion

When `display_currency` is provided, all values (total_in, total_out, net, and line items) are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### Response Format

Returns `CashFlowSummaryWithRates`:

- `lines`: list of `CashFlowLine` (period, type, total_value, count, currency, category)
- `total_in`, `total_out`, `net`: aggregated totals
- `rate_info`: `RateMetadata` (rates used, latest timestamp) if conversion applied

### Transaction Drill-Down

`GET /api/v1/analytics/cash-flow/transactions?period=&type=&category=&currency=&start_date=&end_date=`

Returns individual transactions for a specific cash-flow row. Used by the frontend's lazy-loaded expandable transaction list (drill-down from each type row). Response:

- `transactions`: list of `{ id, date, description, amount, currency }`
- `total_count`: total matching transactions (for "showing X of Y" summary)

#### 11.6 Income by Source

`GET /api/v1/analytics/income-by-source?group_by=month&start_date=&end_date=&display_currency=USD`

Filters `type = 'INCOME'`, groups by period +
`entity_id` + `type` + `currency` + `income_category`, joins `entities` for entity name. Returns `(period, entity_id,
entity_name, type, income_category, currency, total_value, count)`. `income_category` is resolved in SQL: explicit when set, otherwise income into an `EMPLOYER` entity → `salary`, else `other`.

### Currency Conversion

When `display_currency` is provided, all `total_value` amounts are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### Response Format

Returns `IncomeBySourceWithRates`:

- `data`: list of `IncomeBySourceLine` (period, entity_id, entity_name, type, income_category, currency, total_value, count)
- `rate_info`: `RateMetadata` (rates used, latest timestamp) if conversion applied

#### 11.7 Projected Income

`GET /api/v1/analytics/projected-income?start_date=&end_date=&display_currency=USD`

Computes projected income from schedules with type `INCOME`. Generates occurrences based on schedule periodicity within the date range.

### Algorithm

1. Fetch all income schedules from database
2. For each schedule, generate occurrences based on `periodicity_type` (ONE_OFF, DAILY, WEEKLY, MONTHLY, QUARTERLY, ANNUALLY, CUSTOM)
3. Filter occurrences to date range
4. Group by period + entity + type + income_category
5. If `display_currency` provided, convert values using latest exchange rates

### Currency Conversion

When `display_currency` is provided, all projected amounts are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### Response Format

Returns `IncomeBySourceWithRates`:

- `data`: list of `IncomeBySourceLine` (period, entity_id, entity_name, type, income_category, currency, total_value, count)
- `rate_info`: `RateMetadata` (rates used, latest timestamp) if conversion applied

#### 11.8 Dividends

`GET /api/v1/analytics/dividends?start_date=&end_date=`

Filters `income_category = 'dividends'`, groups by `portfolio_asset_id` + `currency`,
joins for asset metadata.

#### 11.9 Fees & Taxes

`GET /api/v1/analytics/fees-taxes?start_date=&end_date=`

- Fees: joins `transaction_fees` + `transactions`. Fee amounts computed by
  `_compute_fee_amount()`: FIXED uses `fixed_amount`, PERCENTAGE uses
  `percentage * tx.total_value / 100`, BOTH sums them, MIN takes the minimum.
- Taxes: joins `transaction_taxes` + `transactions`. Raw amounts.

#### 11.10 Realized Gains (FIFO)

`GET /api/v1/analytics/realized-gains`

Processes all `INVESTMENT_BUY`/`INVESTMENT_SELL` in chronological order per
`(portfolio asset, entity)`. Uses FIFO cost basis: each buy creates a lot with
its own `unit_cost` and `quantity`. On a sell, lots of the **same entity** are
consumed in FIFO order (oldest first); a sell never consumes lots bought at
another entity. `cost_basis = sum of consumed lots' cost`,
`realized_pl = sell_total - cost_basis`. Remaining partial lots carry forward.

A sell that exceeds its entity's holding at that date is rejected at write time (`422`) by the same queue walk, so this response never contains an over-sale.

```mermaid
sequenceDiagram
    actor Client
    participant Svc as analytics_svc
    participant DB as transactions

    Client->>Svc: GET /analytics/realized-gains
    Svc->>DB: SELECT BUY/SELL transactions ORDER BY portfolio_asset_id, entity_id, timestamp ASC
    DB-->>Svc: tx[]
    loop for each (portfolio_asset, entity)
        loop for each tx in chronological order
            alt tx.type = INVESTMENT_BUY
                Svc->>Svc: push lot {qty, unit_cost} to that entity's FIFO queue
            else tx.type = INVESTMENT_SELL
                Svc->>Svc: consume oldest lots (FIFO) from the same entity's queue
                Svc->>Svc: cost_basis = sum of consumed lots' cost
                Svc->>Svc: realized_pl = sell_total - cost_basis
                Svc->>Svc: carry forward any partial remaining lot
            end
        end
    end
    Svc-->>Client: 200 realized_gains[]
```text

---

#### 11.11 Performance Summary

`GET /api/v1/analytics/performance`

Combines holdings P&L (unrealized) + realized gains into a single summary.

#### 11.12 Historical Portfolio Value

`GET /api/v1/analytics/historical?start_date=&end_date=&interval=month&entity_id=&display_currency=USD`

For each bucket date in the range:

1. Get net positions as of that date (`get_net_positions_as_of`).
2. Look up the price of each portfolio asset as of that date (binary search on sorted
   price history).
3. Sum `net_qty * price` for all positions.
4. Add cash balance at that date (snapshot-aware via `get_total_cash_by_currency_as_of` or `get_entity_total_cash_by_currency_as_of`).
5. Convert all values to `display_currency` if provided.
6. Return `(date, total_value)`.

### Currency Conversion

When `display_currency` is provided, all values (asset values and cash) are converted to that currency using latest exchange rates. If no rate exists for a currency, the value is included as-is.

### Cash Inclusion

Cash is included at each date point using snapshot-aware calculations:

- If `entity_id` is null: uses `get_total_cash_by_currency_as_of()` (all entities)
- If `entity_id` is provided: uses `get_entity_total_cash_by_currency_as_of()` (single entity)

```mermaid
sequenceDiagram
    actor Client
    participant Svc as analytics_svc
    participant DB_tx as transactions
    participant DB_pr as prices
    participant DB_cash as cash queries
    participant Rates as get_rate()

    Client->>Svc: GET /analytics/historical?start=&end=&interval=&entity_id=&display_currency=
    Svc->>Svc: generate bucket dates from range at interval
    Svc->>Svc: collect all currencies from positions + cash
    Svc->>Rates: Fetch rates for all currencies → display_currency
    Rates-->>Svc: rate_cache
    loop for each bucket date
        Svc->>DB_tx: get_net_positions_as_of(date) — SELECT qty grouped by portfolio_asset_id WHERE timestamp <= date
        DB_tx-->>Svc: positions[]
        loop for each position
            Svc->>DB_pr: binary search price history for market_code WHERE timestamp <= date
            DB_pr-->>Svc: price_at_date
            Svc->>Svc: value += convert(net_qty * price_at_date, currency)
        end
        Svc->>DB_cash: get_total_cash_by_currency_as_of(date) or get_entity_total_cash_by_currency_as_of(entity_id, date)
        DB_cash-->>Svc: {currency: cash_balance}
        loop for each currency
            Svc->>Svc: value += convert(cash_balance, currency)
        end
        Svc->>Svc: record (date, total_value)
    end
    Svc-->>Client: 200 [{date, total_value}]
```text

---

### 12. Balance Snapshot

A balance snapshot anchors the cash balance of an `(entity, cash_pocket)` pair to
a known absolute value at a point in time. Cash pocket = `COALESCE(payment_currency, currency)`.
All cash balance computations for that pair use the snapshot as the base and only
accumulate transactions strictly posterior to it.

**When to use:** when onboarding an existing account whose transaction history
is not available, or when correcting a known drift between computed and real
balance at a specific date.

**Constraint:** a snapshot cannot be created at a date where transactions or schedules already exist at/after that date for the pair (see §12.1 preconditions). Conversely, transactions and schedules are **not** required to be dated after the latest snapshot — a transaction at any date is reconciled via its snapshot's `BALANCE_ADJUSTMENT` (Tier 5 Reconciliation Model).

#### 12.1 Create Balance Snapshot

| Field | Value |
| ----- | ----- |
| **Trigger** | `POST /api/v1/balance-snapshots` |
| **Body** | `{ entity_id, currency, amount, timestamp, notes? }` |

### Preconditions

- `entity_id` exists in `entities` (not soft-deleted).
- `currency` exists in `currencies`.
- No existing transaction for the same `(entity_id, cash_pocket)` has `timestamp >= snapshot.timestamp` (checked by service — see integrity note below). Cash pocket = `COALESCE(payment_currency, currency)`.

### Sequence

| Step | Table | SQL | Notes |
| ---- | ----- | --- | ----- |
| 1 | — | Validate FK references (entity, currency) | |
| 2 | `transactions` | `SELECT 1 WHERE entity_id=? AND currency=? AND timestamp >= ? LIMIT 1` | Reject if future transactions exist |
| 3 | `schedules` | `SELECT 1 WHERE entity_id=? AND currency=? AND start_date <= ? LIMIT 1` | Reject if existing schedules predate snapshot |
| 4 | `balance_snapshots` | `INSERT INTO balance_snapshots (entity_id, currency, amount, timestamp, notes)` | |
| 5 | — | `commit()` | |

### Postconditions

- A new snapshot row exists.
- `get_cash_balance()` for this `(entity_id, cash_pocket)` pair now uses this snapshot as its base.
- The snapshot's reconciliation `BALANCE_ADJUSTMENT` exists (created/updated via the Tier 5 Reconciliation Model, linked by `balance_snapshot_id`).

### Integrity

- If transactions with `timestamp >= snapshot.timestamp` already exist for the pair, the insert is rejected with 409. The user must either delete those transactions or choose an earlier snapshot date.
- Same check applies to existing schedules with `start_date <= snapshot.timestamp`.
- Only one snapshot per `(entity_id, cash_pocket)` is active at a time; a newer snapshot supersedes older ones in `get_cash_balance()` (older rows are retained for audit but ignored in computation).

```mermaid
sequenceDiagram
    actor Client
    participant Svc as snapshot_svc
    participant DB_tx as transactions
    participant DB_sc as schedules
    participant DB_bs as balance_snapshots

    Client->>Svc: POST /balance-snapshots {entity_id, currency, amount, timestamp}
    Svc->>Svc: validate FKs (entity, currency)
    alt FK validation fails
        Svc-->>Client: 400 / 422
    else
        Svc->>DB_tx: SELECT 1 WHERE entity_id=? AND currency=? AND timestamp >= ? LIMIT 1
        alt conflicting transaction found
            DB_tx-->>Svc: row found
            Svc-->>Client: 409 Conflict (transactions exist on or after snapshot date)
        else
            Svc->>DB_sc: SELECT 1 WHERE entity_id=? AND currency=? AND start_date <= ? LIMIT 1
            alt conflicting schedule found
                DB_sc-->>Svc: row found
                Svc-->>Client: 409 Conflict (schedule starts on or before snapshot date)
            else
                Svc->>DB_bs: INSERT balance_snapshot
                Svc->>Svc: commit()
                Svc-->>Client: 201 Created
            end
        end
    end
```text

#### 12.2 Edit Balance Snapshot

`PUT /api/v1/balance-snapshots/{id}` — updates `amount` or `notes` only.
Changing `timestamp` is not permitted; delete and recreate instead.

#### 12.3 Delete Balance Snapshot

`DELETE /api/v1/balance-snapshots/{id}` → hard DELETE.

- No downstream FK dependencies.
- After deletion, `get_cash_balance()` falls back to the next most recent
  snapshot for the pair, or to summing from zero if none remain.

---

## Integrity Rules Summary

### Referential Integrity

| Rule | Enforcement |
| ---- | ----------- |
| `transactions.entity_id` → `entities.id` | `_resolve_fks` in service layer before INSERT/UPDATE |
| `transactions.currency` → `currencies.code` | Same |
| `transactions.portfolio_asset_id` → `portfolio_assets.id` | Same |
| `transactions.fiscal_exemption_id` → `fiscal_exemptions.id` | Same |
| `transaction_fees.transaction_id` → `transactions.id` | FK constraint at DB level |
| `transaction_taxes.transaction_id` → `transactions.id` | FK constraint at DB level |
| `portfolio_assets.market_code` → `market_assets.market_code` | FK constraint at DB level |
| `prices.market_code` → `market_assets.market_code` | FK constraint at DB level |
| `schedules.entity_id` → `entities.id` | Service-layer validation |
| `schedules.currency` → `currencies.code` | Service-layer validation |
| `balance_snapshots.entity_id` → `entities.id` | Service-layer validation |
| `balance_snapshots.currency` → `currencies.code` | Service-layer validation |

### Atomicity Rules

| Flow | Transaction Scope |
| ---- | ----------------- |
| Single transaction INSERT | Single SQL statement (implicit transaction) |
| Full transaction (tx + fees + taxes) | Explicit `commit()` after all INSERTs; `rollback()` on any error |
| Batch transactions | Explicit transaction around all INSERTs |
| Transfer (OUT + IN + fees) | Explicit transaction around 2 tx INSERTs + fee INSERTs |
| Schedule creation | Explicit transaction: schedule INSERT + `sync_schedule` |
| Schedule materialization | Explicit transaction: transaction INSERT; `rollback()` on error |
| Any PUT/UPDATE | Single SQL statement |
| Any DELETE | Single SQL statement (service pre-checks FK dependencies; handles children or returns 409; DB FK is safety net) |

### Deletion Safety

| Entity | Delete Behavior | Service Pre-check |
| ------ | --------------- | ----------------- |
| Entity | Soft delete (SET `deleted_at`) | Transactions, schedules, or balance_snapshots referencing entity → 409 |
| Currency | Hard DELETE (all rows with code) | References in transactions, schedules, market_assets → 409 |
| Market Asset | Hard DELETE | References in portfolio_assets, prices → 409 |
| Portfolio Asset | Hard DELETE | References in transactions → 409 |
| Transaction | Hard DELETE | Service auto-deletes child fees & taxes first, then deletes transaction |
| Transaction Fee | Hard DELETE | Nothing |
| Transaction Tax | Hard DELETE | Nothing |
| Schedule | Hard DELETE | Nothing (materialized transactions are independent) |
| Price | Hard DELETE | Nothing |
| Fiscal Exemption | Hard DELETE | References in transactions → 409 |
| Balance Snapshot | Hard DELETE | Nothing |

### Business Rules

| Rule | Where Enforced |
| ---- | -------------- |
| `type` must be one of 8 transaction types | DB CHECK constraint |
| `periodicity_type` must be one of 7 schedule types | DB CHECK constraint |
| `entity_type` must be one of 5 entity types | DB CHECK constraint |
| `asset_type` must be one of 8 asset types | DB CHECK constraint |
| `layer` must be core/reserve/satellite | DB CHECK constraint |
| `tracking_mode` must be auto/manual | DB CHECK constraint |
| `distribution_type` must be accumulation/distribution/N/A | DB CHECK constraint |
| `dca_status` must be ongoing/paused/closed | DB CHECK constraint |
| Transfer `amount` must be > 0 | Pydantic model validation |
| Transfer entities must differ | Pydantic model validation |
| Cash balance queries exclude future transactions (`timestamp <= now`) | Raw SQL in analytics_queries.py |
| Entity uniqueness: `(name, entity_type)` unique among non-deleted | Service-layer check before INSERT/UPDATE |

---

## Modeling Limitations and Accepted Simplifications

The following real-world financial scenarios cannot be modeled with the current schema. These are **accepted simplifications** — the system is designed for personal investment tracking, not institutional portfolio management.

### Corporate Actions

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Stock split / reverse split | User manually edits historical transactions (adjusts quantity and unit_price) | No automatic adjustment of historical cost basis. The FIFO calculation will use the user's manually adjusted values. |
| Merger / acquisition | User creates SELL for old asset, BUY for new asset | No automatic mapping of old market_code to new. No cash-in-lieu tracking for fractional shares. |
| Spin-off | User creates separate BUY for spin-off entity | No automatic allocation of cost basis between parent and spin-off. |
| Rights issue / bonus issue | User creates BUY at zero cost | No rights-specific fields (subscription price, ratio). |

### Complex Instruments

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Options, futures, warrants | Not supported | `asset_type` enum does not include OPTION, FUTURE, WARRANT. No fields for strike price, expiration date, or option type (call/put). |
| Convertible bonds | Modeled as bond (FIXED) + separate equity BUY | No conversion feature tracking. User must manually split the conversion event. |
| Structured products | Modeled as ETF/ETC | No barrier levels, knock-in/knock-out conditions, or participation rates. |

### Account Structure

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Joint accounts | Separate entities per owner | No joint account concept. Two users would each have their own entity, requiring manual consolidation. |
| Trust accounts | Entity with type=OTHER | No trust-specific fields (beneficiary, trustee, distribution rules). |
| Retirement accounts (401k, IRA) | Entity with type=BANK or BROKER | No tax-advantaged account tracking. No contribution limit enforcement. No Required Minimum Distribution (RMD) calculation. |

### Tax and Compliance

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Wash sale rules | Not tracked | No mechanism to identify wash sales (selling at a loss and repurchasing within 30 days). User must manually adjust. |
| Tax-loss harvesting | Manual BUY/SELL entries | No automatic identification of tax-loss harvesting opportunities. No wash sale window tracking. |
| Foreign tax credit | Transaction tax entry | No specific foreign tax credit tracking or carryforward. |
| Cost basis methods (LIFO, FIFO, specific ID) | FIFO only | The `get_realized_pnl_fifo` function hardcodes FIFO. No support for LIFO, average cost, or specific identification. |
| Tax lot tracking | Not supported | Transactions are not grouped into tax lots. Each transaction is independent. |
| Tax computation (Phase 4) | Per-ruleset `tax_bases`/`tax_base_rates` + per-operation `tax_definitions` | v1 covers capital gains + dividends + interest; salary/work-income aggregation not yet supported. Progressive brackets for combined income (e.g. Spain savings base) are supported. Category-aware exemptions not yet supported. Each item's tax is attributed by chronological bracket order, not a proportional split (decision 10); foreign withholding is deducted only at the year/`tax_bases` level, never per item (decision 8) — see `doc/plans/tax_definitions_engine.md`. |

### Income Types

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Rental income | INCOME with notes | No property-specific fields (address, tenant, lease dates). |
| Royalty income | INCOME with notes | No royalty-specific fields (license, rate, base). |
| Pension / social security | INCOME with notes | No benefit-specific fields (eligibility date, benefit amount). |
| Crypto staking rewards | INCOME (category dividends or other) | No staking-specific fields (validator, APY, lock period). |

### Portfolio Operations

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Short selling | Not supported | No concept of short positions. All INVESTMENT_SELL transactions assume the user owns the shares. |
| Margin accounts | Not tracked | No margin balance, margin rate, or collateral tracking. |
| Securities lending | Not tracked | No loaned securities, received collateral, or loan fee tracking. |
| Dividend reinvestment (DRIP) | Manual BUY transaction | No automatic reinvestment when dividend is received. User must create separate BUY. |

### Data and Reporting

| Scenario | Current Handling | Limitation |
|----------|-----------------|------------|
| Multi-entity consolidation | Manual via display_currency conversion | No entity group or hierarchy concept. No automatic consolidation across entities. |
| Regulatory reporting | Not supported | No SEC, FINRA, or other regulatory reporting fields. |
| Audit trail | Soft-delete on entities only | No change history tracking. No versioning of transactions. |

### What the System DOES Support Well

Despite these limitations, the current schema effectively models:

- Basic buy/sell of stocks, ETFs, funds, crypto
- Multi-currency transactions with FX rates
- Recurring operations (DCA, salary, fees)
- Cash balance tracking with snapshots
- Dividend and interest income
- Fee and tax tracking per transaction
- Portfolio allocation analysis (by entity, asset class, layer)
- Realized P&L via FIFO
- Income by source and projected income
- Historical portfolio value tracking
