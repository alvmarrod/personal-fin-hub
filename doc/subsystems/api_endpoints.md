# Subsystem: API Endpoints

## Resources Overview

| Resource | Endpoints | Notes |
|----------|-----------|-------|
| **Market Assets** | GET, POST, PUT, DELETE `/market-assets` | Market data from external API |
| **Portfolio Assets** | GET, POST, PUT, DELETE `/portfolio-assets` | User portfolio positions |
| **Portfolio Manual Values** | GET, POST `/portfolio-assets/{id}/manual-values`, DELETE `/portfolio-assets/{id}/manual-values/{value_id}` | Snapshot ledger for manual-tracked assets (UC-45). `PUT /portfolio-assets/{id}` with a manual value also upserts into this ledger |
| **Transactions** | GET, POST, PUT, DELETE `/transactions` | Core resource |
| `/transactions/full` | POST | Create transaction with fees and taxes |
| `/transactions/{id}/full` | GET | Get transaction with fees and taxes |
| `/transactions/batch` | POST | Bulk create transactions |
| **Transaction Fees** | GET, POST, PUT, DELETE `/transaction-fees` | 1:N with transactions |
| **Transaction Taxes** | GET, POST, PUT, DELETE `/transaction-taxes` | 1:N with transactions; each row carries the optional `country_code` of the applied tax |
| **Entities** | GET, POST, PUT, DELETE `/entities` | Brokers, exchanges, counterparties |
| **Fiscal Exemptions** | GET, POST, PUT, DELETE `/fiscal-exemptions` | Tax exemption types |
| **Fiscal Periods** | GET, POST, PUT, DELETE `/fiscal-periods` | Rule-per-date-range assignment (UC-56); rejects overlapping periods |
| **Tax Bases** | GET, POST, PUT, DELETE `/tax-bases` | Ruleset/year-computation rows with nested categories and progressive brackets (UC-49); replaces the retired `/tax-rates` |
| **Tax Definitions** | GET, POST, PUT, DELETE `/tax-definitions` | Tax identities (name/slug); deletion rejected while confirmed rows or liabilities reference them |
| **Tax Liabilities** | GET, POST, PUT, DELETE `/tax-liabilities` | Ruleset + definition + country + optional year rate; unique per identity; deletion removes its linked tax base |
| **Broker Fee Definitions** | GET, POST, PUT, DELETE `/broker-fee-definitions` | Pure broker-fee catalog; deletion rejected while `transaction_fees` rows reference them |
| **Currencies** | GET `/currencies`, GET `/currencies/rates`, GET `/currencies/rates/{code}/{base_code}`, GET `/currencies/rates/{code}/{base_code}/history`, POST `/currencies/sync`, GET `/currencies/holdings`, GET `/currencies/rate-chart` | Read-only + sync. No CRUD UI exposed. |
| **Prices** | GET, POST, PUT, DELETE `/prices` | Daily/timestamped market prices |
| **Market Sync** | POST `/market/sync-prices` | Bulk price fetch from external API (paced + freshness skip) |
| **Asset Analysis** | GET `/market/analysis`, GET `/market/analysis/{market_code}`, POST `/market/sync-fundamentals` | Fundamentals, fair value and five-year trends for the stock watchlist; cached and manually refreshed. See `doc/subsystems/views/asset_analysis.md` |
| **Screener** | GET/POST `/screener/lists`, PATCH/DELETE `/screener/lists/{id}`, GET/POST `/screener/lists/{id}/symbols`, POST `/screener/lists/{id}/symbols/remove`, DELETE `/screener/lists/{id}/symbols/{symbol}`, GET `/screener/lists/{id}`, GET `/screener/lists/{id}/symbols/{symbol}`, POST/GET `/screener/lists/{id}/sync` | Imported ticker lists with stable IDs, list management, background analysis sync, flat rows for client-side filter/sort and the stored detail. See `doc/subsystems/views/screener.md` |
| **Schedules** | GET, POST, PUT, DELETE `/schedules` | Recurring transactions |
| **Balance Snapshots** | GET, POST, PUT, DELETE `/balance-snapshots` | Cash balance anchor for (entity, cash_pocket) pairs |
| **Profiles** | GET, POST `/profiles`, GET, PATCH, DELETE `/profiles/{id}`, POST `/profiles/{id}/unlock` | Multitenancy; the active profile id is sent via the `X-Profile-ID` header on every other request |
| **Updates** | GET `/updates` | Public update-availability check against GitHub Releases (no profile required) |
| **Strategy** | GET/POST `/strategy`, GET `/strategy/drift`, GET `/strategy/history`, PUT/DELETE `/strategy/{effective_from}` | Effective-dated target allocation over five policy buckets; profile-scoped. See `doc/subsystems/views/strategy.md` |
| **Debt** | GET/POST `/debt`, GET/PUT/DELETE `/debt/{id}`, POST `/debt/{id}/payments`, DELETE `/debt/{id}/payments/{payment_id}`, POST `/debt/{id}/rates`, POST `/debt/{id}/settle`, POST `/debt/{id}/cancel`, GET/PUT `/debt/{id}/plan`, GET `/debt/summary`, GET `/debt/counterparties`, POST `/debt/simulate` | Payable and receivable debts with effective-dated rates, payments, an optional plan and early settlement. See `doc/subsystems/views/debt.md` |
| **Retirement** | POST `/retirement/simulate`, GET/POST `/retirement/scenarios`, PUT/DELETE `/retirement/scenarios/{id}` | Four-mode retirement simulator in today's money, plus optional named scenarios (inputs only). See `doc/subsystems/views/retirement.md` |
| **Backups** | GET `/backups`, GET `/backups/activity`, POST `/backups`, GET `/backups/{name}`, POST `/backups/inspect`, POST `/backups/{name}/inspect`, POST `/backups/restore`, POST `/backups/{name}/restore` | System-level, no profile required. See [backups.md](backups.md) |

## Profiles Endpoints

Profile endpoints are public — they never require the `X-Profile-ID` header. All other `/api/v1` endpoints require the active profile id via the `X-Profile-ID` request header; a request without it (or with an unknown id) is rejected with `401`/`404`. Profile-scoping applies to every route→service→query chain over the 10 ownership tables.

### 1. List Profiles

`GET /profiles`

Returns all profiles without password hashes.

### 2. Create Profile

`POST /profiles`

**Payload:**

```json
{
  "name": "Family",
  "password": null
}
```

- `name` — required, unique (`409` on duplicate or empty).
- `password` — optional; hashed with stdlib `pbkdf2_hmac`. `null` = passwordless profile.

### 3. Get Profile

`GET /profiles/{profile_id}`

Returns a single profile (404 if unknown).

### 4. Rename Profile

`PATCH /profiles/{profile_id}`

**Payload:**

```json
{ "name": "Household" }
```

404 if unknown; 409 on duplicate/empty name.

### 5. Set Profile Timezone

`PATCH /profiles/{profile_id}`

**Payload:**

```json
{ "timezone": "Asia/Tokyo" }
```

The profile timezone determines how user-entered dates are interpreted and how stored UTC timestamps are displayed. IANA identifier (e.g. `Asia/Tokyo`, `Europe/Madrid`). Default: browser-detected timezone on first use. 404 if unknown; 422 if invalid timezone.

> **Timezone note**: All timestamps in API responses (`transactions.timestamp`, `balance_snapshots.timestamp`, `manual_values.recorded_at`) are **UTC instants**. The frontend converts them to the profile timezone for display. All user-entered timestamps are interpreted in the profile timezone and converted to UTC for storage. See `doc/timezone_model.md`.

### 6. Unlock Profile

`POST /profiles/{profile_id}/unlock`

**Payload:**

```json
{ "password": "secret" }
```

Verifies the password server-side. 404 if unknown; 401 on wrong password. Passwordless profiles accept any (or no) password. On success returns the profile. This is identification/unlock UX only — **not** an API-level auth barrier (see architecture_overview).

### 7. Delete Profile

`DELETE /profiles/{profile_id}`

Deletes the profile and its own rows across the 10 ownership tables (child-first for FK order). Shared market reference data (`currencies`, `market_assets`, `prices`, `stock_splits`, `scheduler_state`) and other profiles' rows are never touched. 404 if unknown; **409 if it is the last remaining profile**.

## Update Availability Endpoint

### 1. Check for Updates

`GET /updates`

Public endpoint (no `X-Profile-ID` required). Reports whether a newer release exists for the backend and/or frontend in the public GitHub repository (`update_check.repo`, default `alvmarrod/personal-fin-hub`). Releases are listed and filtered by `tag_name` prefix (`backend/` vs `frontend/`); the greatest semantic version per prefix is the "latest". The GitHub global `releases/latest` endpoint is intentionally not used — it points to a single release and cannot represent both independently-versioned components.

**Query:**

| Param | Type | Meaning |
|---|---|---|
| `frontend_version` | string, optional | The frontend's own version, self-reported by the UI (baked from `package.json` at build time). Omitted → the `frontend` field is `null`. |

**Response (200):**

```json
{
  "enabled": true,
  "backend":  { "current": "0.12.0", "latest": "0.12.0", "outdated": false, "url": "https://github.com/alvmarrod/personal-fin-hub/releases/tag/backend/v0.12.0" },
  "frontend": { "current": "0.10.0", "latest": "0.10.0", "outdated": false, "url": "https://github.com/alvmarrod/personal-fin-hub/releases/tag/frontend/v0.10.0" },
  "checked_at": "2026-08-14T00:00:00+00:00"
}
```

**Behaviour:**

- `backend.current` is read from `pyproject.toml` (`project.version`).
- `outdated` is `true` only when the latest release is strictly greater than the current version.
- Results are cached server-side for `update_check.cache_seconds` (default 3600); repeat calls within the TTL do not hit GitHub.
- **Fail-open**: on a GitHub transport/HTTP error the endpoint returns `{ "enabled": true, "error": "unavailable", "backend": null, "frontend": null, "checked_at": ... }` — never a false `outdated`.
- When `update_check.enabled` is false: `{ "enabled": false }`.

## Version Endpoint

`GET /version`

Public endpoint (no `X-Profile-ID` required). Reports the version of the running backend, read from `pyproject.toml` at process start — the same value the update check compares against, so it cannot drift from the release. The sidebar footer shows it next to the frontend's build-time version.

**Response (200):**

```json
{ "version": "0.27.0" }
```

## Transactional Endpoints

### 1. Create Full Transaction

`POST /transactions/full`

Creates transaction with fees and taxes atomically.

> **Reconciliation:** a transaction may be dated at any point in time, including before the latest snapshot for its `(entity_id, cash_pocket)` pair (cash_pocket = `COALESCE(payment_currency, currency)`). Cash-impacting changes are reconciled via the Tier 5 Reconciliation Model (a later snapshot's `BALANCE_ADJUSTMENT` is refreshed; a spend may inject inferred cash — the inject/debit choice is persisted as `cash_handling`, and created injections attach to the spend via `balance_adjustment_links`). Fees and taxes are cash-outs on `entities.main_currency` (converted from their recorded currency when needed); editing them triggers reconciliation of every affected pair. See *Fees and Taxes as Cash Movements* in `calculations/finance.md` §8.
>
> **Sell guard:** creating or editing an `INVESTMENT_SELL` that carries `portfolio_asset_id` is rejected with `422` when the quantity exceeds what its own entity holds at that timestamp (per-entity FIFO rule, `calculations/finance.md` §10.1). The guard applies to `POST /transactions`, `PUT /transactions/{id}`, both `/full` variants, and each row of a batch — a batch that hits it rolls back entirely.

**Payload:**

```json
{
  "transaction": {
    "portfolio_asset_id": 1,
    "quantity": 10,
    "unit_price": 100.5,
    "currency": "USD",
    "timestamp": "2025-09-17T09:00:00Z",
    "type": "INVESTMENT_BUY",
    "payment_currency": "JPY",
    "fx_rate": 150.5
  },
  "fees": [
    {
      "broker_fee_definition_id": 1,
      "fee_type": "BROKER",
      "nature": "PERCENTAGE",
      "fixed_amount": 0,
      "percentage": 0.05,
      "currency": "USD"
    }
  ],
  "taxes": [
    {
      "tax_definition_id": 2,
      "tax_rate": 0.1,
      "tax_amount": 1.0,
      "currency": "USD"
    }
  ]
}
```

### 2. Create Dividend Transaction

`POST /transactions/full`

Withholding taxes linked to dividend transaction.

**Payload:**

```json
{
  "transaction": {
    "portfolio_asset_id": 1,
    "currency": "USD",
    "total_value": 25.00,
    "payment_currency": "JPY",
    "fx_rate": 150.5,
    "timestamp": "2025-09-17T09:00:00Z",
    "type": "INCOME",
    "income_category": "dividends",
    "dividend_type": "regular",
    "record_date": "2025-09-01",
    "payment_date": "2025-09-15"
  },
  "taxes": [
    {
      "tax_definition_id": 3,
      "tax_rate": 15,
      "tax_amount": 3.75,
      "currency": "USD"
    }
  ]
}
```

`quantity`/`unit_price` are intentionally omitted here: UC-10 does not define
dividend semantics for them. `currency` is fixed to the dividend's declared
currency (`USD` here) and never changes regardless of broker conversion;
`total_value` is the gross dividend amount, recorded directly in `currency`. When
the broker converts the payout to a different currency, `payment_currency` and
`fx_rate` capture that separately — as in this example, where the broker lands the
converted amount in JPY.

Note the closing fence of the JSON block is now plain ``` (three backticks, no
language tag), and the explanatory paragraph now sits in its own paragraph after
the fence closes, separated by a blank line — both fix the pre-existing formatting
bug.

### 3. Transfer Between Entities

`POST /transfers`

**Payload:**

```json
{
  "from_entity_id": 1,
  "to_entity_id": 2,
  "amount": 1000,
  "currency": "EUR",
  "timestamp": "2025-09-17T10:00:00Z",
  "fees": [...]
}
```

**Response (201):**

```json
{
  "from_transaction": { "id": 101, "type": "TRANSFER_OUT", "total_value": 1000.0, ... },
  "to_transaction": { "id": 102, "type": "TRANSFER_IN", "total_value": 1000.0, ... },
  "fees": [{ "id": 1, "fee_type": "BROKER", "fixed_amount": 5.0, ... }]
}
```

> **Note:** Cross-currency transfers (different currencies for OUT and IN legs) are documented in UC-12 but not yet implemented. The current implementation uses a single `currency` for both legs.
>
> Transfers move cash only: there is no asset or quantity in the payload. Unknown fields are rejected (`extra="forbid"`), so a body that carries `portfolio_asset_id`/`quantity` returns `422` instead of silently recording a cash transfer.

### 4. Batch Import

`POST /transactions/batch`

Creates multiple transactions atomically. All succeed or all roll back.

**Payload:**

```json
{
  "transactions": [
    {
      "timestamp": "2025-09-17T10:00:00Z",
      "type": "INCOME",
      "entity_id": 1,
      "currency": "EUR",
      "total_value": 1000.0
    },
    {
      "timestamp": "2025-09-17T10:00:00Z",
      "type": "INVESTMENT_BUY",
      "entity_id": 1,
      "portfolio_asset_id": 5,
      "currency": "EUR",
      "quantity": 10,
      "unit_price": 50.0
    }
  ]
}
```

**Response (201):**

```json
{
  "transactions": [
    { "id": 101, "total_value": 1000.0, ... },
    { "id": 102, "total_value": 500.0, ... }
  ]
}
```

### 5. Schedule with Initial Transaction

`POST /schedules/full`

Creates a schedule atomically. The schedule is self-contained: it embeds `total_value`, `currency`, `entity_id`, `type`, and `notes` directly. When the APScheduler runtime fires, it builds a new transaction from these embedded fields.

> **Reconciliation:** a schedule's `start_date` may precede existing snapshots; when it fires, the materialized transaction follows the Tier 5 Reconciliation Model.

**Payload:**

```json
{
  "schedule": {
    "description": "Monthly DCA",
    "start_date": "2025-01-01",
    "periodicity_type": "MONTHLY",
    "entity_id": 1,
    "currency": "USD",
    "type": "INVESTMENT_BUY",
    "total_value": 500.0,
    "income_category": null,
    "notes": "Monthly investment"
  }
}
```

**Response (201):**

```json
{
  "schedule": {
    "id": 1,
    "description": "Monthly DCA",
    "start_date": "2025-01-01",
    "end_date": null,
    "periodicity_type": "MONTHLY",
    "custom_cron": null,
    "entity_id": 1,
    "currency": "USD",
    "type": "INVESTMENT_BUY",
    "total_value": 500.0,
    "notes": "Monthly investment"
  },
  "transaction": {
    "id": 101,
    "timestamp": "2025-01-01T00:00:00Z",
    "type": "INVESTMENT_BUY",
    "entity_id": 1,
    "currency": "USD",
    "total_value": 500.0,
    "notes": "Monthly investment",
    ...
  }
}
```

> **Note:** `transaction` is only returned if `start_date` is today. Otherwise it is `null`.

### 6. Create Balance Snapshot

`POST /balance-snapshots`

Creates a balance snapshot that anchors the cash balance of an `(entity_id, cash_pocket)` pair to a known absolute value at a point in time. Cash pocket = `COALESCE(payment_currency, currency)`. The snapshot's `amount` is the target balance; the system reconciles it with a signed `BALANCE_ADJUSTMENT` (Tier 5 Reconciliation Model), including for the first snapshot of a pair. All transactions with `timestamp > snapshot.timestamp` and matching cash pocket accumulate on top of this base.

**Payload:**

```json
{
  "entity_id": 1,
  "currency": "EUR",
  "amount": 5000.0,
  "timestamp": "2025-01-01T00:00:00Z",
  "notes": "Initial balance at account opening"
}
```

**Pre-checks**

- `entity_id` must exist (not soft-deleted).
- `currency` must exist.
- No existing transaction for the same pair may have `timestamp >= snapshot.timestamp` (409 if violated).
- No existing schedule for the same pair may have `start_date <= snapshot.timestamp` (409 if violated).

**Response (201):**

```json
{
  "id": 1,
  "entity_id": 1,
  "currency": "EUR",
  "amount": 5000.0,
  "timestamp": "2025-01-01T00:00:00Z",
  "notes": "Initial balance at account opening"
}
```

### 7. Entity Endpoints

`GET /entities` — List all non-deleted entities
`GET /entities/{entity_id}` — Get single entity by ID
`GET /entities/{entity_id}/dependents` — Check if entity has dependent records

**Entity Model:**

```json
{
  "id": "integer",
  "name": "string",
  "entity_type": "enum [BROKER, BANK, EMPLOYER, EXCHANGE, OTHER]",
  "main_currency": "string (currency code) | null",
  "supports_multi_currency": "boolean (default true; false requires main_currency and locks every cash pocket to it)",
  "country": "string | null",
  "description": "string | null"
}
```

**Dependents Response:**

```json
{
  "has_transactions": "boolean",
  "has_balance_snapshots": "boolean",
  "has_schedules": "boolean"
}
```

**Notes:**

- All entity queries exclude soft-deleted rows (`deleted_at IS NULL`).
- The `dependents` endpoint is used by the UI to show a warning icon when delete should be blocked.
- Entity soft-delete (DELETE `/entities/{id}`) blocks if any of these flags is true (returns 409).

---

### 8. Market Sync

`POST /market/sync-prices`

Fetches current prices and OHLCV history for active auto-tracked portfolio assets from the external Market API and stores them in `prices`. Query parameters control pacing and freshness:

| Param | Type | Default | Meaning |
|---|---|---|---|
| `full` | bool | `false` | `true` = fetch every auto-tracked symbol; `false` = skip symbols fetched < `max_age_hours` ago |
| `pace` | float | `2` | Seconds to sleep between symbol requests (avoid provider throttling) |
| `max_age_hours` | float | `1` | Freshness skip window (interactive syncs only) |

Behaviour:

- `tracking_mode = manual` assets are always skipped.
- `last_synced_at` (per `market_assets`) is updated only on success; failed symbols are retried next run.
- **Single-flight**: at most one sync runs at a time; concurrent callers are rejected/short-circuited.
- On an open circuit it returns `{ "synced": 0, "circuit_open": true, "skipped": [...] }` without contacting the API.

Response: `{ "synced": <count>, "results": [{ "market_code", "price" | "error" }] }`.

---

### 9. Holding at a Date (sell form)

`GET /transactions/held-assets?entity_id=&at=&exclude_transaction_id=`

Returns the quantity each portfolio asset had in that entity **strictly before** `at`, for entities and dates where the amount is greater than zero:

```json
[{ "portfolio_asset_id": 3, "quantity": 5.0 }]
```

- One call feeds both the Sell asset list and its quantity limit in the Add/Edit transaction modals, so the form and the write guard cannot disagree.
- `exclude_transaction_id` drops the row being edited, so a sell does not count against itself.
- Same-timestamp rows are ordered by id, matching the FIFO walk.

---

## Models

### Profile

```json
{
  "id": "integer",
  "name": "string",
  "has_password": "boolean",
  "created_at": "datetime",
  "updated_at": "datetime"
}
```

`password_hash` is never returned by the API.

### MarketAsset

```json
{
  "market_code": "string",
  "ticker": "string | null",
  "asset_type": "enum [STOCK, ETF, ETC, FUND, INDEX FUND, CURRENCY, CRYPTO, OTHER]",
  "asset_class": "enum [FI, VI, corp FI, Sovereign FI, mix FI, REIT, Gold, Monetary] | null",
  "currency_code": "string",
  "name": "string",
  "description": "string | null",
  "exchange": "string | null"
}
```

### PortfolioAsset

```json
{
  "id": "integer",
  "market_code": "string",
  "distribution_type": "enum [accumulation, distribution, N/A] | null",
  "dca_status": "enum [ongoing, paused, closed] | null",
  "layer": "enum [core, reserve, satellite] | null",
  "tactic": "boolean",
  "desired_weight": "decimal | null",
  "ter": "decimal | null",
  "tracking_mode": "enum [auto, manual]",
  "current_value_manual": "decimal | null",
  "is_active": "boolean",
  "closing_date": "date | null",
  "notes": "string | null",
  "transactions": ["PortfolioAssetTransaction"]
}
```

> **Manual-tracked assets** (`tracking_mode = manual`): `current_value_manual` writes are transparently upserted into the `manual_values` ledger (UC-45). `current_value_manual` in responses reflects the latest ledger entry for manual assets; the raw legacy column remains a fallback only.
>
> **Per-buy detail**: `transactions` holds the asset's buy transactions, each with its entity (broker), so the frontend can expand the asset row and show how the position is split across brokers. It is populated only for assets with an open position (a remaining per-entity FIFO lot); it is an empty array otherwise.

### PortfolioAssetTransaction

A buy transaction that makes up an asset's position, as returned inside `PortfolioAsset.transactions`.

```json
{
  "id": "integer",
  "timestamp": "datetime",
  "type": "enum [INVESTMENT_BUY, INVESTMENT_SELL]",
  "investment_transaction_category": "enum [NORMAL, DCA, REBALANCE] | null",
  "entity_id": "integer",
  "entity_name": "string",
  "quantity": "decimal",
  "unit_price": "decimal",
  "total_value": "decimal",
  "currency": "string",
  "payment_currency": "string | null",
  "fx_rate": "decimal | null",
  "display_value": "decimal | null"
}
```

`display_value` is the lot's cost basis (`total_value`) converted to the `display_currency` query parameter at the buy's transaction date (§16.4). It is `null` when no `display_currency` is given.text

### ManualValue

```json
{
  "id": "integer",
  "portfolio_asset_id": "integer",
  "value": "decimal",
  "effective_date": "date",
  "recorded_at": "datetime",
  "notes": "string | null"
}
```

### Transaction

```json
{
  "id": "integer",
  "portfolio_asset_id": "integer | null",
  "entity_id": "integer",
  "timestamp": "datetime",
  "type": "enum [INCOME, MONEY_OUT, INVESTMENT_BUY, INVESTMENT_SELL, TRANSFER, TRANSFER_IN, TRANSFER_OUT, BALANCE_ADJUSTMENT, FX_CONVERSION]",
  "investment_transaction_category": "enum [NORMAL, DCA, REBALANCE] | null",
  "income_category": "enum [salary, other, dividends, interest, cashback] | null",
  "quantity": "decimal | null",
  "unit_price": "decimal | null",
  "currency": "string",
  "total_value": "decimal",
  "gross_amount": "decimal | null",
  "net_amount": "decimal | null",
  "payment_currency": "string | null",
  "fx_rate": "decimal | null",
  "settlement_date": "date | null",
  "fiscal_exemption_id": "integer | null",
  "dividend_type": "enum [regular, special, qualified] | null",
  "record_date": "date | null",
  "payment_date": "date | null",
  "notes": "string | null",
  "balance_snapshot_id": "integer | null",
  "balance_snapshot_timestamp": "datetime | null (read-only: the linked snapshot's timestamp)",
  "balance_snapshot_amount": "decimal | null (read-only: the linked snapshot's target amount)",
  "cash_handling": "enum [inject, debit, debit_pocket_main, inject_pocket_main] | null",
  "cash_handling_effective": "enum [inject, debit, debit_pocket_main, inject_pocket_main] | null (spends only: the policy the engine resolved — the stored cash_handling when set; otherwise the legacy anchor heuristic for non-buy spends; buys without a stored mode resolve to inject_pocket_main. Read-only and derived; it may differ from cash_effect. Kept for API compatibility and debugging)",
  "cash_effect": "enum [inject, debit, absorbed] | null (spends only: what the spend actually did to its pocket)",
  "cash_pocket": "string | null (COALESCE(payment_currency, currency); for FX_CONVERSION this is the destination)",
  "auto_generated": "boolean (true for system-created FX conversions; read-only)",
  "fx_conversion_id": "integer | null (buys only: the linked FX_CONVERSION)",
  "injection_transaction_id": "integer | null (spends only: the linked inferred-cash adjustment)",
  "funding_transaction_ids": "integer[] | null (buys only: the generated FX conversion)",
  "attached_transaction_ids": "integer[] | null"
}
```

### TransactionFee

```json
{
  "id": "integer",
  "transaction_id": "integer",
  "broker_fee_definition_id": "integer | null",
  "fee_type": "enum [BROKER, FX, PLATFORM, OTHER]",
  "nature": "enum [FIXED, PERCENTAGE, BOTH, MIN]",
  "fixed_amount": "decimal",
  "percentage": "decimal",
  "currency": "string"
}
```

### TransactionTax

```json
{
  "id": "integer",
  "transaction_id": "integer",
  "tax_definition_id": "integer",
  "tax_rate": "decimal | null",
  "tax_amount": "decimal",
  "currency": "string"
}
```

### Entity

```json
{
  "id": "integer",
  "name": "string",
  "entity_type": "enum [BROKER, BANK, EMPLOYER, EXCHANGE, OTHER]",
  "main_currency": "string (currency code) | null",
  "supports_multi_currency": "boolean (default true; false requires main_currency and locks every cash pocket to it)",
  "country": "string | null",
  "description": "string | null"
}
```

### FiscalExemption

```json
{
  "id": "integer",
  "exemption_type": "string (e.g., NISA, ISA, 401k, Pension)",
  "description": "string | null",
  "exemption_amount": "decimal",
  "exemption_rate": "decimal (100 = 100%)",
  "exemption_rate_limit": "decimal | null"
}
```

### TaxRate

```json
{
  "id": "integer",
  "ruleset_key": "string (spain, japan, default, latest, none)",
  "category": "string (capital_gains, dividends)",
  "from_amount": "decimal (lower bound of bracket, default 0)",
  "to_amount": "decimal | null (null = unbounded top bracket)",
  "rate": "decimal (fraction, e.g. 0.19 = 19%)",
  "year_start": "integer | null (null = default/fallback for all years)"
}
```

### TaxablePnlItem

```json
{
  "transaction_id": "integer",
  "market_code": "string | null",
  "ticker": "string | null",
  "name": "string | null",
  "category": "string (capital_gains, dividends)",
  "date": "date",
  "native_amount": "decimal (gross in native currency)",
  "display_amount": "decimal (plain FX conversion of native_amount at transaction date, §16.4)",
  "taxable_amount": "decimal (rule-converted §16.2 then exemption-reduced §17.4, display currency)",
  "tax_owed": "decimal (computed from brackets)",
  "source": "string (computed, confirmed)",
  "fiscal_rule": "string | null (frozen rule snapshot, resolved by the operation's date — sell date, or a dividend's `payment_date` fallback `timestamp`)",
  "tax_policy": "string | null (linked exemption policy, e.g. NISA)",
  "currency": "string (native currency)"
}
```

### Schedule

```json
{
  "id": "integer",
  "description": "string",
  "start_date": "date",
  "end_date": "date | null",
  "periodicity_type": "enum [ONE_OFF, DAILY, WEEKLY, MONTHLY, QUARTERLY, ANNUALLY, CUSTOM]",
  "custom_cron": "string | null",
  "linked_transaction_id": "integer | null",
  "entity_id": "integer | null",
  "currency": "string | null",
  "type": "enum [INCOME, MONEY_OUT, INVESTMENT_BUY, INVESTMENT_SELL, TRANSFER, TRANSFER_IN, TRANSFER_OUT, BALANCE_ADJUSTMENT, FX_CONVERSION] | null",
  "income_category": "enum [salary, other, dividends, interest, cashback] | null",
  "total_value": "number | null",
  "notes": "string | null"
}
```

### BalanceSnapshot

```json
{
  "id": "integer",
  "entity_id": "integer",
  "currency": "string",
  "amount": "number",
  "timestamp": "datetime",
  "notes": "string | null"
}
```

## Implementation Status

- **Profiles** — `GET/POST /profiles`, `GET/PATCH/DELETE /profiles/{id}`, `POST /profiles/{id}/unlock` — **implemented** (110 tests across `test_profiles.py` + `test_profile_scoping.py` + `test_profile_isolation.py`); profile scoping via `X-Profile-ID` applies to all ownership endpoints
- **All CRUD endpoints** under `/api/v1` (entities, market_assets, portfolio_assets, fiscal_exemptions, fiscal_periods, transactions, transaction_fees, transaction_taxes, prices, schedules, balance_snapshots) — **implemented**
- **Tax bases, tax definitions, broker fee definitions** — `GET/POST/PUT/DELETE /tax-bases`, `/tax-definitions`, `/broker-fee-definitions` — **implemented** (replaces the retired `/tax-rates` endpoint; see UC-49). Catalog tables are global (no `profile_id` column) but still require the `X-Profile-ID` header via the route dependency, matching `market-assets`.
- **Portfolio manual valuations** — `GET/POST /portfolio-assets/{id}/manual-values`, `DELETE /portfolio-assets/{id}/manual-values/{value_id}` — backend **implemented**; frontend history UI **pending** (UC-45)
- **Currencies**: Read-only + sync endpoints (no CRUD UI) — **implemented**
- **Composite endpoints:**
  - `POST /transactions/full` — implemented (7 tests)
  - `POST /transfers` — implemented (15 tests)
  - `POST /transactions/batch` — implemented (7 tests)
  - `POST /schedules/full` — implemented (6 tests)
- **Scheduler (APScheduler):** implemented (18 tests) — background job runner at app startup, auto-sync on schedule CRUD, materializes transactions from schedule embedded fields

### Analytics Endpoints

- `GET /analytics/dashboard` — Dashboard summary
- `GET /analytics/holdings` — Holdings with P&L
- `GET /analytics/allocation?dimension=layer|asset_type|currency|asset_class|entity` — Allocation grouped by dimension
- `GET /analytics/cash-flow?group_by=&start_date=&end_date=&display_currency=` — Cash flow analysis. Groups by period + type + currency + category. Each `CashFlowLine` now carries `category` (income_category for INCOME, investment_transaction_category for INVESTMENT_BUY/INVESTMENT_SELL, NULL for MONEY_OUT and excluded types). The frontend renders three expandable levels: Inflows/Outflows → periods (most recent first, each with subtotal) → component types with per-currency totals. Category-level breakdown is expanded on demand.
- `GET /analytics/cash-flow/transactions?period=&type=&category=&currency=&start_date=&end_date=` — Individual transactions for a specific cash-flow row. Returns a lightweight list of transactions matching the given period, type, category, and currency. Used by the frontend's lazy-loaded drill-down (expandable transaction list within each type row).
- `GET /analytics/dividends?start_date=&end_date=&display_currency=` — Dividend income grouped by asset. Lines carry native-currency totals plus `count`; when `display_currency` is provided, each line additionally carries `total_dividends_display` (per-asset sum converted at each payment's transaction-date rate, §16.4), which powers the Dividends page's "Total Dividends" card, distribution chart, and table "Amount" column.
- `GET /analytics/fees-taxes?start_date=&end_date=` — Fee and tax totals
- `GET /analytics/performance?display_currency=&locale=` — Performance summary (all amounts converted to `display_currency` when provided; defaults to `USD`). Realized P&L is converted per sell via its frozen `fiscal_rule` snapshot (period-based); `locale` (e.g. `es-ES`) drives the fallback rule for period-less sells (`es` → `spain`, `ja` → `japan`, else `default`). Response includes `rule_key`, `rate_fallbacks` (closest-in-time / no-rate fallback flags, §16.4), and `realized_pl_pct` — realized P&L as a percentage of the display-currency cost basis of the sold lots, converted per sale under its frozen rule via `ConvertedSale.cost_basis_display` (§11.3; `0.0` when nothing sold). Also returns investment income: `total_dividends`, `dividend_yield_pct` (§14.3, ÷ invested historic) and `total_interest`, each payment converted at its own transaction-date rate (fallback scopes `dividends`/`interest`). `total_return` = unrealized + realized trading + dividends (interest excluded); see §6 performance variant.
- `GET /analytics/realized-gains` — Per-asset realized gains (native FIFO, no conversion). Includes buys/sells of deactivated portfolio assets.
- `GET /analytics/taxable-pnl-extended?display_currency=&locale=&ruleset=` — Extended taxable P&L: same fiscal-year grouping as `/analytics/taxable-pnl` plus per-line-item detail (`items[]` with quantity, proceeds, cost basis, native/display amounts, per-item core tax and a per-`tax_definitions` `taxes[]` breakdown — `tax_definition_id`, `slug`, `name`, `computed`, `confirmed` (§17.11/§17.12)) and a per-category tax breakdown per year. Powers the Tax page's expandable rows.
- `GET /analytics/taxable-pnl?display_currency=&locale=&ruleset=` — Taxable P&L grouped per fiscal year (realized gains + dividends, exemptions applied). `ruleset` defaults to the locale-derived rule and also drives the fiscal-year start (§17). Extended response includes per-item `tax_owed` (bracket-attributed core tax, null when no `tax_bases` row is configured for the ruleset+year), `taxes[]` per `tax_definitions` (§17.12), `total_tax_owed` (null when no base is configured), `combined_base` (non-null when categories share a progressive bracket), and `default_ruleset` (locale-inferred or profile override).
- `GET /analytics/historical?start_date=&end_date=&interval=&entity_id=&display_currency=` — Historical portfolio value (total + investment); `entity_id` scopes it.
- `GET /analytics/historical-by-asset-class?start_date=&end_date=&interval=&entity_id=&display_currency=` — Historical value split into one row per `(date, asset_class)`; `CASH` is its own class and manual-tracked assets sit in their market class.
- `GET /analytics/cash-balances` — Derived cash per `(entity, cash pocket)` as of now.
- `GET /analytics/cash-by-currency-history?start_date=&end_date=&interval=&entity_id=&currency=` — Derived cash per pocket over time. Each point is the balance at the end of its period (capped at `end_date`).
- `GET /analytics/holdings-by-entity` — Cross-tabulation entity × asset_class
- `GET /analytics/investment-market-cycle?scope=` — Investment Market Cycle status object. `scope` is required and one of `usa`, `japan`, `spain-eurozone`, `global` (lowercase keys; `global` reserved). Returns the engine output contract (`doc/systems/market_cycle/state_engine.md` §9): `current_state` (`{id, name}`), `current_state_since`, `metrics[]` (the six inputs: level/direction with values and formulas), `active_transitions[]` (status, direction, priority, `held_months`/`required_months`, and evaluated `signals[]` with values, conditions, and formulas), `entry_signals`, `ambiguous_confirmation`, `last_update`. Computed per request from the derived metrics via the stateless engine. **implemented**. An unknown scope, or a scope with no wired inputs yet (`japan`, `global` today), returns **400**. Requires `X-Profile-ID` via the router dependency. (View spec: `doc/subsystems/views/investment_market_cycle.md`.)

All analytics endpoints implemented and tested (141 tests in `test_analytics.py`, plus taxable-P&L suites; `GET /analytics/investment-market-cycle` covered by `test_market_cycle_endpoint.py`).

### Currency Analytics Endpoints

- `GET /currencies/holdings?start_date=&end_date=&display_currency=` — Historical holdings by currency, converted to display currency. Returns time series with per-currency breakdown and latest raw values.
- `GET /currencies/rate-chart?base_currency=&start_date=&end_date=` — Exchange rate datasets for charting. Applies JPY special handling (right Y-axis, inverted values).

Both endpoints implemented and tested (10 tests).
