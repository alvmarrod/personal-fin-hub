# Subsystem: Database

## Backups

The database is automatically backed up daily, around migrations, and on demand.
Backups use the stdlib `sqlite3.Connection.backup()` API (consistent under
concurrent writes), are verified after creation, and pruned to `BACKUP_RETENTION`
newest files. See `doc/subsystems/backups.md` for the full design, env config
(`BACKUP_ENABLED`/`BACKUP_DIR`/`BACKUP_TIMEZONE`/`BACKUP_CRON`/`BACKUP_RETENTION`),
and restore procedure.

## Schema Source

`backend/db/schema.sql`

## Tables

### profiles

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `name` | TEXT | NOT NULL, UNIQUE |
| `password_hash` | TEXT | NULL = passwordless profile |
| `default_fiscal_rule` | TEXT | NULL = locale-inferred; non-null = user override for the default ruleset |
| `timezone` | TEXT | IANA identifier (e.g. `Asia/Tokyo`). The profile's current timezone: all user-entered dates are interpreted in this zone, all stored UTC timestamps are displayed in this zone. Default: browser-detected timezone on first use. See `doc/timezone_model.md` |
| `created_at` | TEXT | NOT NULL DEFAULT (datetime('now')) — stored as UTC instant |
| `updated_at` | TEXT | NOT NULL DEFAULT (datetime('now')) — stored as UTC instant |

Every user-created table below carries a `profile_id INTEGER REFERENCES profiles(id)` column scoping its rows to a profile. Market reference data (`currencies`, `market_assets`, `prices`, `market_fundamentals`, `stock_splits`) and `scheduler_state` are shared and intentionally not profile-scoped.

### market_assets

| Column | Type | Constraints |
|--------|------|-------------|
| `market_code` | TEXT | PRIMARY KEY |
| `ticker` | TEXT | Exchange-specific (e.g., "AAPL.US", "TEF.MC") |
| `asset_type` | TEXT | NOT NULL, CHECK (STOCK, ETF, ETC, FUND, INDEX FUND, CURRENCY, CRYPTO, OTHER) |
| `asset_class` | TEXT | CHECK (FI, VI, corp FI, Sovereign FI, mix FI, REIT, Gold, Monetary) |
| `currency_code` | TEXT | REFERENCES currencies(code) |
| `name` | TEXT | |
| `description` | TEXT | |
| `exchange` | TEXT | |
| `last_synced_at` | DATETIME | Last successful market-API fetch for this code (price-sync freshness skip) |

### portfolio_assets

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `market_code` | TEXT | NOT NULL, REFERENCES market_assets(market_code) |
| `distribution_type` | TEXT | CHECK (accumulation, distribution, N/A) |
| `dca_status` | TEXT | CHECK (ongoing, paused, closed) |
| `layer` | TEXT | CHECK (core, reserve, satellite) |
| `tactic` | BOOLEAN | DEFAULT FALSE |
| `desired_weight` | REAL | Target weight 0-100% |
| `ter` | REAL | Total Expense Ratio (e.g., 0.5 = 0.5%) |
| `tracking_mode` | TEXT | CHECK (auto, manual), DEFAULT 'auto' |
| `current_value_manual` | REAL | **Legacy** fallback valuation. Source of truth is the `manual_values` ledger (UC-45); kept in sync on writes for pre-ledger data |
| `is_active` | BOOLEAN | DEFAULT TRUE |
| `closing_date` | DATE | |
| `notes` | TEXT | |

### transactions

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `timestamp` | DATETIME | NOT NULL — UTC instant. User-meaningful time: interpreted in the profile timezone on input, converted to UTC for storage. See `doc/timezone_model.md` |
| `type` | TEXT | NOT NULL, CHECK (INCOME, MONEY_OUT, INVESTMENT_BUY, INVESTMENT_SELL, TRANSFER, TRANSFER_IN, TRANSFER_OUT, BALANCE_ADJUSTMENT, FX_CONVERSION, DEBT_IN, DEBT_OUT). `DEBT_IN`/`DEBT_OUT` are debt cash movements: neither income nor expenses |
| `investment_transaction_category` | TEXT | CHECK (NORMAL, DCA, REBALANCE). Investment-only; only set for `type = INVESTMENT_BUY/INVESTMENT_SELL` |
| `income_category` | TEXT | CHECK (salary, other, dividends, interest, cashback). Strict subclassification of `INCOME` transactions; drives the Income page category chart. Only set for `type = INCOME`. Null falls back to entity derivation in analytics |
| `entity_id` | INTEGER | NOT NULL, REFERENCES entities(id) |
| `portfolio_asset_id` | INTEGER | REFERENCES portfolio_assets(id) |
| `quantity` | REAL | |
| `unit_price` | REAL | |
| `currency` | TEXT | NOT NULL, REFERENCES currencies(code) |
| `total_value` | REAL | Computed by service layer (quantity * unit_price if not provided) |
| `gross_amount` | REAL | Before fees and tax |
| `net_amount` | REAL | After fees and tax |
| `payment_currency` | TEXT | REFERENCES currencies(code) |
| `fx_rate` | REAL | 1 currency = X payment_currency |
| `settlement_date` | DATE | |
| `fiscal_exemption_id` | INTEGER | References fiscal_exemptions(id) |
| `fiscal_rule` | TEXT | Rule key (`spain`/`japan`/`default`/`latest`/`none`) snapshotted at creation for `INVESTMENT_SELL` (resolved by sell date) and for dividend `INCOME` transactions (`income_category='dividends'`, resolved by `payment_date`, fallback `timestamp`). Guarantees past operations are never recomputed when fiscal periods change. NULL = no period matched AND the profile has no `default_fiscal_rule` — the read path then infers from the locale (`es → spain`, `ja → japan`, else `default`). |
| `dividend_type` | TEXT | CHECK (regular, special, qualified); only meaningful when `income_category='dividends'` |
| `record_date` | DATE | Dividend eligibility date; only meaningful when `income_category='dividends'` |
| `payment_date` | DATE | Dividend payment date; only meaningful when `income_category='dividends'` |
| `notes` | TEXT | User annotation |
| `balance_snapshot_id` | INTEGER | REFERENCES balance_snapshots(id). Set on a snapshot's reconciliation `BALANCE_ADJUSTMENT`; NULL for ordinary transactions and for injected (inferred-cash) adjustments. Mutually exclusive with rows in `balance_adjustment_links`. |
| `cash_handling` | TEXT | Cash-handling choice persisted at record time (Pydantic-validated, no SQL CHECK): `'inject'`, `'debit'`, `'debit_pocket_main'`, `'inject_pocket_main'`; NULL = default decided at record time. For `INVESTMENT_BUY` it selects the funding chain (pocket → main-currency conversion → inferred cash). Not used to change balance math directly — it records the intent for later reconciliation passes |
| `auto_generated` | INTEGER | NOT NULL, DEFAULT 0. `1` = created by the funding engine (an automatic `FX_CONVERSION`). Read-only: edit or delete the buy instead. `0` = user-recorded row |

### transaction_cash_flows (view)

Normalizes every transaction into one signed cash movement per pocket. Normal rows contribute one row keyed by `COALESCE(payment_currency, currency)`. An `FX_CONVERSION` contributes two: `-total_value` in `currency` (source) and `+gross_amount` (or `total_value × fx_rate`) in `payment_currency` (destination). Cash rollups and the balance walk read this view, so both sides of a conversion count once.

| Column | Type | Meaning |
|--------|------|---------|
| `transaction_id` | INTEGER | Source `transactions.id` |
| `profile_id` | INTEGER | Profile scope |
| `entity_id` | INTEGER | Owning entity |
| `timestamp` | DATETIME | UTC instant |
| `currency` | TEXT | Pocket the movement belongs to |
| `amount` | REAL | Signed movement |

### balance_adjustment_links

Attachment table linking an injected `BALANCE_ADJUSTMENT` to the same-day spends it funds (one injection may fund several spends; see Tier 5 Reconciliation Model in `calculations/finance.md` §8). Snapshot-linked adjustments do NOT appear here — they use `transactions.balance_snapshot_id`.

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `balance_adjustment_id` | INTEGER | NOT NULL, REFERENCES transactions(id) ON DELETE CASCADE; must reference a `BALANCE_ADJUSTMENT` row |
| `linked_transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) ON DELETE CASCADE; must reference a spend row (`INVESTMENT_BUY`, `MONEY_OUT`, `TRANSFER_OUT`) of the same `entity_id` recorded on the adjustment's date + 1 day. For cross-currency injections, the spend's `currency` may differ from the adjustment's currency (the adjustment targets the spend's cash pocket) |

### transaction_funding_links

Attachment table linking the generated `FX_CONVERSION` that funds an `INVESTMENT_BUY` to the buy. The conversion debits the entity's main currency and credits the buy's cash pocket at the buy instant. Generated and owned by the buy: rebuilt only when a funding input changes, deleted with it, and read-only on its own.

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) ON DELETE CASCADE; the funded buy |
| `funding_transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) ON DELETE CASCADE; the generated `FX_CONVERSION` |

### transaction_fees

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) |
| `broker_fee_definition_id` | INTEGER | NULL, REFERENCES broker_fee_definitions(id) — which named fee this is; NULL = unnamed/legacy row |
| `fee_type` | TEXT | NOT NULL, CHECK (BROKER, FX, PLATFORM, OTHER) |
| `nature` | TEXT | NOT NULL, CHECK (FIXED, PERCENTAGE, BOTH, MIN) |
| `fixed_amount` | REAL | DEFAULT 0.0 |
| `percentage` | REAL | DEFAULT 0.0 |
| `currency` | TEXT | NOT NULL, REFERENCES currencies(code) |

### transaction_taxes

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) |
| `tax_definition_id` | INTEGER | NOT NULL, REFERENCES tax_definitions(id) — tax identity, see `doc/plans/tax_liabilities.md` |
| `country_code` | TEXT | NULL, ISO 3166-1 alpha-2 country that levied this applied tax. NULL = not set (legacy rows); the transaction editor warns |
| `tax_rate` | REAL | |
| `tax_amount` | REAL | |
| `currency` | TEXT | NOT NULL, REFERENCES currencies(code) |

### schedules

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `description` | TEXT | NOT NULL |
| `start_date` | DATE | NOT NULL — profile-tz calendar date. Interpreted in the profile timezone; materialized transactions use this date at midnight (profile-tz) converted to UTC |
| `end_date` | DATE | — profile-tz calendar date. NULL = no end |
| `periodicity_type` | TEXT | NOT NULL, CHECK (ONE_OFF, DAILY, WEEKLY, MONTHLY, QUARTERLY, ANNUALLY, CUSTOM) |
| `custom_cron` | TEXT | |
| `linked_transaction_id` | INTEGER | REFERENCES transactions(id) |
| `entity_id` | INTEGER | REFERENCES entities(id) |
| `currency` | TEXT | REFERENCES currencies(code) |
| `type` | TEXT | Transaction type for materialized transactions |
| `income_category` | TEXT | CHECK (salary, other, dividends, interest, cashback). Optional; copied onto every materialized transaction |
| `total_value` | REAL | Amount per occurrence. For a debt schedule it is the starting estimate; the debt service supplies the amount at fire time |
| `notes` | TEXT | |
| `debt_id` | INTEGER | REFERENCES debts(id). When set, the scheduler records a debt payment and stops on settlement |

> **Note on `linked_transaction_id`:** This column exists in the schema but is **currently unused**. The schedule materialization logic (scheduler/scheduler.py) reads embedded fields (`entity_id`, `currency`, `type`, `total_value`, `notes`) directly from the schedule row and creates a new transaction from scratch. The `linked_transaction_id` column was designed for a previous iteration where schedules would copy a template transaction. It is retained in the schema for potential future use (e.g., tracking which transaction originally inspired a schedule) but no code currently reads or writes it.

### schedule_occurrences

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `schedule_id` | INTEGER | NOT NULL, REFERENCES schedules(id) |
| `occurrence_date` | TEXT | NOT NULL — profile-tz calendar date. The date the schedule fired (in the profile timezone), used for deduplication |
| `transaction_id` | INTEGER | NOT NULL, REFERENCES transactions(id) |
| UNIQUE | (schedule_id, occurrence_date) | |

Each row records that `schedule_id` fired for `occurrence_date` and produced `transaction_id`. The scheduler checks this table **before** creating any materialized transaction — if a row exists, the fire is skipped. This survives manual edits to the transaction's timestamp, amount, or notes because the occurrence record is never modified by the user.

The `[schedule:N]` tag in `transactions.notes` becomes optional — it is kept as a convenience label but is no longer used for deduplication.

### balance_snapshots

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `entity_id` | INTEGER | NOT NULL, REFERENCES entities(id) |
| `currency` | TEXT | NOT NULL, REFERENCES currencies(code) |
| `amount` | REAL | NOT NULL |
| `timestamp` | DATETIME | NOT NULL — UTC instant. User-meaningful time: interpreted in the profile timezone on input, converted to UTC for storage. See `doc/timezone_model.md` |
| `notes` | TEXT | |

### manual_values

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `portfolio_asset_id` | INTEGER | NOT NULL, REFERENCES portfolio_assets(id) |
| `value` | REAL | NOT NULL — total position value |
| `effective_date` | DATE | NOT NULL |
| `recorded_at` | DATETIME | NOT NULL DEFAULT now — UTC instant. User-meaningful time: interpreted in the profile timezone on input, converted to UTC for storage |
| `notes` | TEXT | |
| UNIQUE | (portfolio_asset_id, effective_date) | Upserted, never duplicated |

Time-series snapshot ledger for manual-tracked assets (UC-45). Each row states the **total position value** of a `tracking_mode = manual` asset as of `effective_date` — the manual-mode analog of `prices` (for auto assets) and `balance_snapshots` (for cash). Value is in the asset's native currency (inherited from `market_assets.currency_code`). Buy/sell activity is tracked separately in `transactions`; the ledger only records valuations. Revaluing on a date that already has a snapshot replaces that date's row (UPSERT).

### currencies

| Column | Type | Constraints |
|--------|------|-------------|
| `code` | TEXT | NOT NULL |
| `base_code` | TEXT | NOT NULL |
| `rate` | REAL | NOT NULL |
| `timestamp` | DATETIME | NOT NULL — UTC instant. System time: market reference rates, always UTC, no profile-tz conversion |
| PRIMARY KEY | (code, base_code, timestamp) | |

### prices

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `market_code` | TEXT | NOT NULL, REFERENCES market_assets(market_code) |
| `timestamp` | DATETIME | NOT NULL — UTC instant. System time: market prices, always UTC, no profile-tz conversion |
| `price` | REAL | NOT NULL |
| `provider` | TEXT | |

### market_fundamentals

| Column | Type | Constraints |
|--------|------|-------------|
| `market_code` | TEXT | PRIMARY KEY, REFERENCES market_assets(market_code) |
| `fetched_at` | TEXT | NOT NULL — UTC instant of the last successful fetch |
| `provider` | TEXT | NOT NULL DEFAULT `market-api` |
| `payload` | TEXT | NOT NULL — JSON with `info`, `financials`, `balance_sheet`, `cashflow`, `dividends` |

Global market cache, shared across profiles. One row per market asset. The
asset analysis is derived on request; nothing is stored. `fetched_at` changes
only on success. Deleting a market asset deletes its row. Added by migration
`036_market_fundamentals`.

### screener_lists

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `name` | TEXT | NOT NULL UNIQUE |
| `created_at` | TEXT | UTC instant |

Stable screener list identity. A rename changes only `name`; symbols, analyses
and saved browser state stay attached to the ID. Added by migration
`038_screener_lists`.

### screener_symbols

| Column | Type | Constraints |
|--------|------|-------------|
| `list_id` | INTEGER | NOT NULL, REFERENCES screener_lists(id), part of the primary key |
| `symbol` | TEXT | NOT NULL, part of the primary key |
| `fetched_at` | TEXT | UTC instant of the last successful fetch |
| `analysis` | TEXT | Compact `StockAnalysis` JSON; null until the first sync |

Global cache for imported screener lists. One row per `(list_id, symbol)`.
The analysis is the same shape as the watchlist detail, stored at sync time.
Added by migration `037_screener_universe`; moved to `list_id` by
`038_screener_lists`.

### screener_sync

| Column | Type | Constraints |
|--------|------|-------------|
| `list_id` | INTEGER | PRIMARY KEY, REFERENCES screener_lists(id) |
| `status` | TEXT | `idle`, `running`, `done` or `error` |
| `total` | INTEGER | Number of symbols in the list |
| `done` | INTEGER | Fetched in the current run |
| `failed` | INTEGER | Failed in the current run |
| `started_at` | TEXT | UTC instant |
| `finished_at` | TEXT | UTC instant |
| `message` | TEXT | Last error, or the fresh-row count |

Progress and state for the background sync. Added by migration
`037_screener_universe`; moved to `list_id` by `038_screener_lists`.

### entities

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `name` | TEXT | NOT NULL |
| `entity_type` | TEXT | NOT NULL, CHECK (BROKER, BANK, EMPLOYER, EXCHANGE, OTHER) |
| `main_currency` | TEXT | REFERENCES currencies(code); NULL until set. The entity's main pocket: fee/tax cash-outs charge this pair (converted from the recorded currency when they differ). NULL fallback = the fee's own recorded pair, no conversion. Also the enforced cash pocket when `supports_multi_currency = FALSE` (see below) |
| `supports_multi_currency` | BOOLEAN | NOT NULL, default TRUE (migration backfilled existing rows to TRUE). TRUE = the entity can hold cash in several currencies (e.g. IBKR): `payment_currency` is free and defaults to NULL. FALSE = one account currency (e.g. Trade Republic): every cash pocket is locked to `main_currency` — investments default `payment_currency` to it and reject another pocket, cash transactions and snapshots must use it, with `fx_rate` auto-filled when needed. CHECK: if FALSE, `main_currency` must be set |
| `country` | TEXT | |
| `description` | TEXT | |
| `deleted_at` | DATETIME | DEFAULT NULL |

### fiscal_exemptions

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `exemption_type` | TEXT | NOT NULL (e.g., NISA, ISA, 401k) |
| `description` | TEXT | |
| `exemption_amount` | REAL | DEFAULT 0 |
| `exemption_rate` | REAL | DEFAULT 100 (100%) |
| `exemption_rate_limit` | REAL | NULL = no limit |

### strategy_targets

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `effective_from` | DATE | NOT NULL — profile-timezone calendar date |
| `bucket` | TEXT | NOT NULL — `equities`, `bonds`, `cash`, `real_estate`, `gold` |
| `target_pct` | REAL | NOT NULL, CHECK 0–100 |
| `updated_at` | TEXT | NOT NULL DEFAULT (datetime('now')) |

One set is the five rows sharing `(profile_id, effective_from)`. The unique key
is `(profile_id, effective_from, bucket)`. The target for a date is the newest
set that started on or before it. Removed with its profile.

### debts

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `direction` | TEXT | NOT NULL, CHECK (`payable`, `receivable`) |
| `counterparty_name` | TEXT | NOT NULL; free text |
| `description` | TEXT | |
| `currency` | TEXT | NOT NULL, REFERENCES currencies(code) |
| `principal` | REAL | NOT NULL, CHECK >= 0 |
| `start_date` | DATE | NOT NULL — profile-tz calendar date |
| `term_months` | INTEGER | |
| `maturity_date` | DATE | |
| `installment_mode` | TEXT | NOT NULL, CHECK (`equal_payment`, `equal_principal`, `interest_only`, `manual`) |
| `installment_amount` | REAL | |
| `principal_per_installment` | REAL | |
| `day_count` | TEXT | NOT NULL, CHECK (`monthly`, `actual_365`, `actual_360`, `thirty_360`) |
| `rate_reset_mode` | TEXT | NOT NULL, CHECK (`recalculate_installment`, `keep_installment`) |
| `review_period_months` | INTEGER | 1, 3, 6 or 12; NULL = no review |
| `disbursement_mode` | TEXT | NOT NULL, CHECK (`pocket`, `none`) |
| `disbursement_entity_id` | INTEGER | REFERENCES entities(id) |
| `disbursement_date` | DATE | |
| `status` | TEXT | NOT NULL, CHECK (`active`, `settled`, `cancelled`) |
| `settled_at` | DATE | |
| `settled_amount` | REAL | |
| `settlement_adjustment` | REAL | Paid minus the computed payoff |
| `notes` | TEXT | |
| `created_at`, `updated_at` | TEXT | DEFAULT (datetime('now')) |

Outstanding, accrued interest and the projection are **not** stored; the debt
service derives them from the rates and payments.

### debt_rates

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `debt_id` | INTEGER | NOT NULL, REFERENCES debts(id) |
| `effective_from` | DATE | NOT NULL — profile-tz calendar date |
| `annual_rate` | REAL | NOT NULL, CHECK 0–100 |
| `created_at` | TEXT | DEFAULT (datetime('now')) |

Unique on `(debt_id, effective_from)`. A debt always has at least one row; a
fixed rate is one row.

### debt_plan_entries

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `debt_id` | INTEGER | NOT NULL, REFERENCES debts(id) |
| `period_no` | INTEGER | NOT NULL |
| `due_date` | DATE | NOT NULL; unique on `(debt_id, due_date)` |
| `payment_amount` | REAL | NOT NULL |
| `principal_amount`, `interest_amount` | REAL | NOT NULL |
| `fees_amount`, `insurance_amount`, `other_amount` | REAL | DEFAULT 0 |
| `imported_at` | TEXT | DEFAULT (datetime('now')) |

The lender's amortisation table. Reference data: the next entry pre-fills a
payment and supplies the scheduled amount. Future entries can be replaced.

### debt_payments

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `debt_id` | INTEGER | NOT NULL, REFERENCES debts(id) |
| `paid_at` | DATE | NOT NULL |
| `amount` | REAL | NOT NULL |
| `principal_amount`, `interest_amount` | REAL | NOT NULL DEFAULT 0 |
| `fees_amount`, `insurance_amount`, `other_amount` | REAL | NOT NULL DEFAULT 0 |
| `kind` | TEXT | NOT NULL, CHECK (`regular`, `extra`, `settlement`) |
| `transaction_id` | INTEGER | REFERENCES transactions(id) |
| `plan_entry_id` | INTEGER | REFERENCES debt_plan_entries(id) |
| `notes` | TEXT | |
| `created_at` | TEXT | DEFAULT (datetime('now')) |

One row per cash movement. Only `principal_amount` reduces the outstanding.
Editing or deleting the linked transaction re-derives the payment.

### retirement_scenarios

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | NOT NULL, REFERENCES profiles(id) |
| `name` | TEXT | NOT NULL; unique on `(profile_id, name)` |
| `mode` | TEXT | NOT NULL, CHECK (`income_from_capital`, `capital_for_income`, `save_to_capital`, `save_to_income`) |
| `current_age` | INTEGER | |
| `retirement_age` | INTEGER | NOT NULL |
| `life_expectancy` | INTEGER | |
| `current_savings` | REAL | |
| `capital_at_retirement` | REAL | |
| `target_monthly_income` | REAL | |
| `annual_return` | REAL | NOT NULL |
| `created_at`, `updated_at` | TEXT | DEFAULT (datetime('now')) |

Saved retirement simulations. The table stores the inputs only; results are
always recomputed by the pure retirement engine. Numeric fields are nullable
because each mode requires a different subset; the service validates the subset.
Removed with its profile.

### fiscal_periods

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `profile_id` | INTEGER | REFERENCES profiles(id) |
| `rule_key` | TEXT | NOT NULL — one of the PnlRule registry keys (`spain`, `japan`, `default`, `latest`, `none`) |
| `start_date` | DATE | NOT NULL |
| `end_date` | DATE | NULL = open-ended (no end) |

Assigns a fiscal rule to a date range for a profile. The rule governing an operation is the period containing its **operation date** — the sell date for `INVESTMENT_SELL`, or the `payment_date` (fallback `timestamp`) for a dividend `INCOME` transaction — resolved and frozen onto the transaction at creation (`transactions.fiscal_rule`). No period covers the operation date → the profile's `default_fiscal_rule` is snapshotted. If the profile default is also unset, the snapshot is NULL and the read path falls back to the locale-inferred default (`es → spain`, `ja → japan`, else `default`). `rule_key = 'none'` means "no rule" and converts identically to `default`. Overlapping periods within a profile are rejected. See UC-56.

### tax_bases

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `ruleset_key` | TEXT | NOT NULL — one of the PnlRule registry keys |
| `name` | TEXT | NOT NULL |
| `computation` | TEXT | NOT NULL, CHECK (`progressive`, `flat`) |
| `flat_rate` | REAL | NULL — only set when `computation = 'flat'` |
| `year_start` | INTEGER | NULL = default/fallback for all years |

Replaces the hardcoded `TaxModel` classes (`SavingsCombinedTaxModel`/`FlatPerCategoryTaxModel`) with versioned data: one row per ruleset (+ optional year) declares how that ruleset's annual tax is shaped. See `doc/plans/tax_definitions_engine.md`, UC-49, `calculations/finance.md` §17.7.

### tax_base_categories

| Column | Type | Constraints |
|--------|------|-------------|
| `tax_base_id` | INTEGER | NOT NULL, REFERENCES tax_bases(id) |
| `category` | TEXT | NOT NULL, CHECK (`capital_gains`, `dividends`, `interest`) |

Composite primary key (`tax_base_id`, `category`). Which income categories feed a given base. Fixed per ruleset — not year-versioned.

### tax_base_rates

| Column | Type | Constraints |
|--------|------|-------------|
| `tax_base_id` | INTEGER | NOT NULL, REFERENCES tax_bases(id) |
| `from_amount` | REAL | NOT NULL — lower bound of bracket |
| `to_amount` | REAL | NULL = unbounded top bracket |
| `rate` | REAL | NOT NULL — fraction (e.g. 0.19 = 19%) |

Only present when the parent `tax_bases.computation = 'progressive'`.

### tax_definitions

Tax identity (`slug`, `name`), shared by computed liabilities and confirmed `transaction_taxes` rows. Legacy columns `ruleset_key`, `rate`, `year_start` remain for migration compatibility and are ignored when liabilities exist. Seeded slugs include `spain_savings`, `japan_capital`, `default_savings`, `spain_itf`, `foreign_withholding` and `local_tax`. See `doc/plans/tax_liabilities.md`.

### tax_liabilities

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `ruleset_key` | TEXT | NOT NULL |
| `tax_definition_id` | INTEGER | NOT NULL, REFERENCES tax_definitions(id) |
| `country_code` | TEXT | NULL, ISO 3166-1 alpha-2 (default ruleset NULL) |
| `year_start` | INTEGER | NULL = all years |
| `rate` | REAL | per-operation rate (0–1); NULL for annual/manual liabilities |

Unique per `(ruleset_key, tax_definition_id, COALESCE(country_code, ''), COALESCE(year_start, 0))`. An annual liability has a `tax_bases` row with `tax_bases.liability_id`; a per-operation liability uses `rate`; a manual liability has neither and is confirmed-only. Zero or more liabilities per ruleset. See `doc/plans/tax_liabilities.md`.

### broker_fee_definitions

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `name` | TEXT | NOT NULL |

Pure catalog, no formula — the user selects a named fee and enters its amount manually. Linked from `transaction_fees.broker_fee_definition_id`.

## Relationships

- portfolio_assets (many) → market_assets (one)
- transactions (many) → portfolio_assets (one) via portfolio_asset_id
- transactions (many) → entities (one)
- transactions (many) → balance_snapshots (one) via balance_snapshot_id (reconciliation adjustments only; NULL otherwise)
- transactions (many) → fiscal_exemptions (one)
- transaction_fees (many) → transactions (one)
- transaction_fees (many) → broker_fee_definitions (one) via broker_fee_definition_id (nullable)
- transaction_taxes (many) → transactions (one)
- transaction_taxes (many) → tax_definitions (one) via tax_definition_id
- debts (many) → profiles (one)
- debts (many) → entities (one) via disbursement_entity_id
- debts (many) → currencies (one)
- debt_rates (many) → debts (one)
- debt_payments (many) → debts (one)
- debt_payments (many) → transactions (one)
- debt_payments (many) → debt_plan_entries (one)
- debt_plan_entries (many) → debts (one)
- schedules (many) → debts (one) via debt_id
- retirement_scenarios (many) → profiles (one)
- prices (many) → market_assets (one)
- market_fundamentals (one) → market_assets (one)
- manual_values (many) → portfolio_assets (one) via portfolio_asset_id
- balance_snapshots (many) → entities (one)
- balance_snapshots (many) → currencies (one)
- fiscal_periods (many) → profiles (one)
- tax_base_categories (many) → tax_bases (one)
- tax_base_rates (many) → tax_bases (one)

## Design Notes

- Denormalized schema optimized for analytics
- Tax bases (`tax_bases` + `tax_base_categories` + `tax_base_rates`) and per-operation tax/fee definitions (`tax_definitions`, `broker_fee_definitions`) are user-editable data, not code — see `doc/plans/tax_definitions_engine.md`.
- Dividend withholding is modeled as a generic `tax_definitions` row (`slug='foreign_withholding'`, `rate=NULL`) with no liability, linked via `transaction_taxes.tax_definition_id` on dividend (`income_category='dividends'`) transactions — never auto-applied, always user-entered. A local levy uses the `local_tax` slug. The same definition can appear twice with different `country_code` values; confirmed taxes are informational and never reduce the computed annual tax. Migration `040_abs_transaction_tax_amount` normalizes legacy negative amounts with `ABS`; `041_tax_liabilities` creates the liability catalog.
- portfolio_assets.is_active can be derived from transactions but denormalized for performance
- portfolio_assets has no entity column: entity is transaction-level (`transactions.entity_id`). A single portfolio asset may hold buys at more than one entity. FIFO cost basis and position accounting run per `(portfolio_asset, entity)` (see `calculations/finance.md` §10); the asset's own row aggregates across its entities.
- balance_snapshots anchor the cash balance of an (entity, cash_pocket) pair to a known value at a point in time. Cash pocket = `COALESCE(payment_currency, currency)` — the currency in which the cash actually lands. The snapshot's `amount` is the target balance at its `timestamp`; a signed `BALANCE_ADJUSTMENT` transaction (linked via `transactions.balance_snapshot_id`) reconciles the gap between the target and the transactions recorded before it. Injected (inferred-cash) adjustments are standalone (`balance_snapshot_id = NULL`) and attach to the same-day spends they fund through `balance_adjustment_links`; deleting the last linked spend deletes the adjustment. Spends persist their cash-handling choice in `cash_handling`.
- transaction_fees and transaction_taxes are cash-outs charged to `entities.main_currency` (converted from their recorded currency when needed; NULL main currency = own recorded pair, no conversion). Every balance computation includes this term; see Tier 5 Reconciliation Model in `calculations/finance.md` §8.
- manual_values anchor the total value of a manual-tracked portfolio asset at a point in time (`effective_date`), the manual-mode analog of balance_snapshots/prices. All valuation reads consume the ledger and fall back to the legacy `portfolio_assets.current_value_manual` column only when it is empty.

## Schema Migrations

Migrations live in `backend/db/migrations/` as versioned modules (`NNN_name.py`), applied in version order by `db/connection.py:_run_migrations()`. The current schema (`schema.sql`) bakes in the latest shape for fresh installs; migrations bring existing databases up to date incrementally.

### Contract

Each migration module must export two functions:

- `up(conn)` — idempotent apply. Safe to run even when the end-state is already present (uses `IF NOT EXISTS`, existence-guarded `ALTER TABLE`, etc.).
- `verify(conn) -> bool` — **postcondition check**: `True` iff the migration's end-state is present in the schema.

### Runner

The runner is **verification-based**. `schema_migrations` is a cache, not an authority:

```
for each migration module in version order:
    if recorded AND verify(conn):   continue   # end-state already present
    up(conn)                                   # idempotent re-run if stale/missing
    if not verify(conn): raise                 # end-state not reached → fail loudly
    record version (INSERT OR REPLACE)
```

This design makes migration application self-healing:

| DB state | Behavior |
|---|---|
| Fresh install (current `schema.sql`) | verify passes for every migration → each is recorded, `up` runs as a no-op |
| Legacy pre-profiles DB | `008.verify` fails → 008 runs → `profile_id` added + backfilled to `Default` |
| Recorded-but-not-applied (e.g. a bad bootstrap marked 008 applied without running it) | `008.verify` fails → 008 re-runs (idempotent) → repaired on next boot |

### Per-migration postconditions

| Version | `verify` |
|---|---|
| 001_purchase_date | `portfolio_assets` lacks `purchase_date` |
| 002_backfill_snapshots | `True` (pure data backfill, no schema postcondition) |
| 003_stock_splits | `stock_splits` table exists |
| 004_schedule_asset | `schedules` has `portfolio_asset_id` |
| 005_manual_values | `manual_values` table exists |
| 006_transfer_types | `transactions` CHECK includes `TRANSFER_IN` |
| 007_schedule_occurrences | `schedule_occurrences` table exists |
| 008_profiles | `profiles` exists, every ownership table has `profile_id`, and a profile row is present |
| 009_market_asset_last_synced | `market_assets` has `last_synced_at` (passes vacuously when the table is absent) |
| 010_income_category | `transactions` and `schedules` have `income_category` |
| 011_rename_investment_category | `transactions` has `investment_transaction_category` |
| 012_fiscal_periods | `fiscal_periods` table exists and `transactions` has `fiscal_rule` |
| 013_tax_rates | `tax_rates` table exists and `profiles` has `default_fiscal_rule` |
| 014_add_cashback_category | `transactions` and `schedules` DDL include `cashback` in the `income_category` CHECK |

### Design notes

- **Why verify, not the tracking table:** a previous bootstrap recorded all migrations as applied without running them, leaving DBs where `schema_migrations` claimed `008_profiles` was applied while no ownership table had a `profile_id` column. The verification-based runner repairs such DBs on next startup.
- **Default profile seeding** is owned by migration 008 (`_migrate_profiles`); `main.seed_default_profile` is a guarded fallback and no longer creates the schema, so it cannot mask an unmigrated DB.
- **Data-only migrations** (002 backfill, 007 backfill) have no schema postcondition; re-running is idempotent and safe.
- The tracking table is updated with `INSERT OR REPLACE` so re-applied migrations refresh `applied_at`.
- Migrations are also applied when the app is restarted; a recorded-but-broken migration self-heals on the next boot without manual intervention.

## Currency Rate Model: Market vs Applied

The system has two separate mechanisms for currency rates serving different purposes:

### 1. `currencies` table — Market Reference Rate

Time-series of market exchange rates. Used for portfolio valuation, historical analytics, and as a reference baseline.

- Populated periodically from external market data sources
- Represents the mid-market rate at a given timestamp
- Accessed via `GET /currencies/rates/{code}/{base_code}` with optional `at` parameter

### 2. `transactions.fx_rate` — Transaction-Applied Rate

The actual exchange rate applied by the broker/counterparty in a specific operation. Captures the real rate including spreads, commissions, or any deviation from market.

- Recorded at transaction time from the broker's conversion
- Brokers do not publish rates continuously — only observable when a conversion occurs
- Stored per-transaction alongside `payment_currency`

### Why both exist

The two rates can (and often do) differ due to broker spreads. Each serves a distinct purpose:

| Scenario | Market Rate (`currencies`) | Applied Rate (`transactions.fx_rate`) |
|----------|---------------------------|--------------------------------------|
| Portfolio valuation | ✅ Used to price holdings at market value | ❌ Not relevant |
| Cash flow tracking | ❌ Not needed | ✅ Records actual money moved |
| Tax calculation | Reference for FMV computation | Actual proceeds if relevant |
| Performance analytics | Benchmark for return calculation | Used to isolate broker cost impact |
| Spread analysis | Base reference | Compared against to compute broker cost |

**Example:**

```text
Market rate (currencies):  EUR→USD = 1.1000
Broker applied (fx_rate): EUR→USD = 1.0850  (includes 15bps spread)
Transaction invests USD 1,085 using EUR 1,000
```text

### Why no separate "broker rate sheet"

Brokers do not publish continuous rate feeds like market data providers. Their conversion rate is only observable at the moment of a transaction. Modeling it as `transactions.fx_rate` is sufficient and avoids maintaining a separate rate table that would be sparsely populated.
