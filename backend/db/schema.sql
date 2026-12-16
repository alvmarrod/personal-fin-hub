CREATE TABLE currencies (
    code TEXT NOT NULL,
    base_code TEXT NOT NULL,
    rate REAL NOT NULL,
    timestamp DATETIME NOT NULL,
    PRIMARY KEY (code, base_code, timestamp)
);

CREATE TABLE profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    default_fiscal_rule TEXT,
    timezone TEXT DEFAULT 'Asia/Tokyo',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('BROKER', 'BANK', 'EMPLOYER', 'EXCHANGE', 'OTHER')),
    main_currency TEXT REFERENCES currencies(code),
    supports_multi_currency INTEGER NOT NULL DEFAULT 1,
    country TEXT,
    description TEXT,
    deleted_at DATETIME DEFAULT NULL,
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_entities_profile ON entities(profile_id);

CREATE TABLE fiscal_exemptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exemption_type TEXT NOT NULL,
    description TEXT,
    exemption_amount REAL DEFAULT 0,
    exemption_rate REAL DEFAULT 100,
    exemption_rate_limit REAL,
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_fiscal_exemptions_profile ON fiscal_exemptions(profile_id);

CREATE TABLE market_assets (
    market_code TEXT PRIMARY KEY,
    ticker TEXT,
    asset_type TEXT NOT NULL CHECK (asset_type IN ('STOCK', 'ETF', 'ETC', 'FUND', 'INDEX FUND', 'CURRENCY', 'CRYPTO', 'OTHER')),
    asset_class TEXT CHECK (asset_class IN ('FI', 'VI', 'corp FI', 'Sovereign FI', 'mix FI', 'REIT', 'Gold', 'Monetary')),
    currency_code TEXT REFERENCES currencies(code),
    name TEXT,
    description TEXT,
    exchange TEXT,
    last_synced_at DATETIME
);

CREATE TABLE portfolio_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_code TEXT NOT NULL REFERENCES market_assets(market_code),
    distribution_type TEXT CHECK (distribution_type IN ('accumulation', 'distribution', 'N/A')),
    dca_status TEXT CHECK (dca_status IN ('ongoing', 'paused', 'closed')),
    layer TEXT CHECK (layer IN ('core', 'reserve', 'satellite')),
    tactic BOOLEAN DEFAULT FALSE,
    desired_weight REAL,
    ter REAL,
    tracking_mode TEXT CHECK (tracking_mode IN ('auto', 'manual')) DEFAULT 'auto',
    current_value_manual REAL,
    is_active BOOLEAN DEFAULT TRUE,
    closing_date DATE,
    notes TEXT,
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_portfolio_assets_profile ON portfolio_assets(profile_id);

CREATE TABLE transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('INCOME', 'MONEY_OUT', 'INVESTMENT_BUY', 'INVESTMENT_SELL', 'TRANSFER', 'TRANSFER_IN', 'TRANSFER_OUT', 'BALANCE_ADJUSTMENT', 'FX_CONVERSION', 'DEBT_IN', 'DEBT_OUT')),
    investment_transaction_category TEXT CHECK (investment_transaction_category IN ('NORMAL', 'DCA', 'REBALANCE')),
    income_category TEXT CHECK (income_category IN ('salary', 'other', 'dividends', 'interest', 'cashback')),
    entity_id INTEGER NOT NULL REFERENCES entities(id),
    portfolio_asset_id INTEGER REFERENCES portfolio_assets(id),
    quantity REAL,
    unit_price REAL,
    currency TEXT NOT NULL REFERENCES currencies(code),
    total_value REAL,
    gross_amount REAL,
    net_amount REAL,
    payment_currency TEXT REFERENCES currencies(code),
    fx_rate REAL,
    settlement_date DATE,
    fiscal_exemption_id INTEGER REFERENCES fiscal_exemptions(id),
    fiscal_rule TEXT,
    dividend_type TEXT CHECK (dividend_type IN ('regular', 'special', 'qualified')),
    record_date DATE,
    payment_date DATE,
    dividend_currency TEXT REFERENCES currencies(code),
    dividend_payment_currency TEXT REFERENCES currencies(code),
    dividend_fx_rate REAL,
    notes TEXT,
    balance_snapshot_id INTEGER REFERENCES balance_snapshots(id),
    cash_handling TEXT,
    auto_generated INTEGER NOT NULL DEFAULT 0,
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_transactions_profile ON transactions(profile_id);

-- One signed cash movement per pocket. An FX conversion debits its source and
-- credits its destination, so it contributes one row per side.
CREATE VIEW transaction_cash_flows AS
SELECT
    t.id AS transaction_id,
    t.profile_id,
    t.entity_id,
    t.timestamp,
    COALESCE(t.payment_currency, t.currency) AS currency,
    CASE
        WHEN t.type IN ('INCOME', 'INVESTMENT_SELL', 'TRANSFER_IN', 'DEBT_IN') THEN COALESCE(t.gross_amount, t.total_value)
        WHEN t.type IN ('MONEY_OUT', 'INVESTMENT_BUY', 'TRANSFER_OUT', 'DEBT_OUT') THEN -COALESCE(t.gross_amount, t.total_value)
        WHEN t.type = 'BALANCE_ADJUSTMENT' THEN COALESCE(t.total_value, 0.0)
        ELSE 0
    END AS amount
FROM transactions t
WHERE t.type <> 'FX_CONVERSION'
UNION ALL
SELECT t.id, t.profile_id, t.entity_id, t.timestamp, t.currency, -COALESCE(t.total_value, 0.0)
FROM transactions t
WHERE t.type = 'FX_CONVERSION'
UNION ALL
SELECT t.id, t.profile_id, t.entity_id, t.timestamp, t.payment_currency,
       COALESCE(t.gross_amount, t.total_value * t.fx_rate)
FROM transactions t
WHERE t.type = 'FX_CONVERSION';

CREATE TABLE balance_adjustment_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    balance_adjustment_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    linked_transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    UNIQUE(balance_adjustment_id, linked_transaction_id)
);
CREATE INDEX IF NOT EXISTS idx_balance_adjustment_links_adj ON balance_adjustment_links(balance_adjustment_id);
CREATE INDEX IF NOT EXISTS idx_balance_adjustment_links_tx ON balance_adjustment_links(linked_transaction_id);

CREATE TABLE transaction_funding_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    funding_transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    UNIQUE(transaction_id, funding_transaction_id)
);
CREATE INDEX IF NOT EXISTS idx_transaction_funding_links_tx ON transaction_funding_links(transaction_id);
CREATE INDEX IF NOT EXISTS idx_transaction_funding_links_funding ON transaction_funding_links(funding_transaction_id);

CREATE TABLE transaction_fees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id),
    broker_fee_definition_id INTEGER REFERENCES broker_fee_definitions(id),
    fee_type TEXT NOT NULL CHECK (fee_type IN ('BROKER', 'FX', 'PLATFORM', 'OTHER')),
    nature TEXT NOT NULL CHECK (nature IN ('FIXED', 'PERCENTAGE', 'BOTH', 'MIN')),
    fixed_amount REAL DEFAULT 0.0,
    percentage REAL DEFAULT 0.0,
    currency TEXT NOT NULL REFERENCES currencies(code),
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_transaction_fees_profile ON transaction_fees(profile_id);

CREATE TABLE transaction_taxes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id),
    tax_definition_id INTEGER NOT NULL REFERENCES tax_definitions(id),
    country_code TEXT,
    tax_rate REAL,
    tax_amount REAL,
    currency TEXT NOT NULL REFERENCES currencies(code),
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_transaction_taxes_profile ON transaction_taxes(profile_id);

CREATE TABLE prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_code TEXT NOT NULL REFERENCES market_assets(market_code),
    timestamp DATETIME NOT NULL,
    price REAL NOT NULL,
    provider TEXT,
    UNIQUE(market_code, timestamp)
);

CREATE TABLE market_fundamentals (
    market_code TEXT PRIMARY KEY REFERENCES market_assets(market_code),
    fetched_at TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'market-api',
    payload TEXT NOT NULL
);

CREATE TABLE screener_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE screener_symbols (
    list_id INTEGER NOT NULL REFERENCES screener_lists(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    fetched_at TEXT,
    analysis TEXT,
    PRIMARY KEY (list_id, symbol)
);

CREATE TABLE screener_sync (
    list_id INTEGER PRIMARY KEY REFERENCES screener_lists(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'idle',
    total INTEGER NOT NULL DEFAULT 0,
    done INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    finished_at TEXT,
    message TEXT
);

CREATE TABLE balance_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id INTEGER NOT NULL REFERENCES entities(id),
    currency TEXT NOT NULL REFERENCES currencies(code),
    amount REAL NOT NULL,
    timestamp DATETIME NOT NULL,
    notes TEXT,
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_balance_snapshots_profile ON balance_snapshots(profile_id);


CREATE TABLE debts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    direction TEXT NOT NULL CHECK (direction IN ('payable', 'receivable')),
    counterparty_name TEXT NOT NULL,
    description TEXT,
    currency TEXT NOT NULL REFERENCES currencies(code),
    principal REAL NOT NULL CHECK (principal >= 0),
    start_date DATE NOT NULL,
    term_months INTEGER,
    maturity_date DATE,
    installment_mode TEXT NOT NULL CHECK (installment_mode IN ('equal_payment', 'equal_principal', 'interest_only', 'manual')),
    installment_amount REAL,
    principal_per_installment REAL,
    day_count TEXT NOT NULL CHECK (day_count IN ('monthly', 'actual_365', 'actual_360', 'thirty_360')),
    rate_reset_mode TEXT NOT NULL CHECK (rate_reset_mode IN ('recalculate_installment', 'keep_installment')),
    review_period_months INTEGER,
    disbursement_mode TEXT NOT NULL CHECK (disbursement_mode IN ('pocket', 'none')),
    disbursement_entity_id INTEGER REFERENCES entities(id),
    disbursement_date DATE,
    status TEXT NOT NULL CHECK (status IN ('active', 'settled', 'cancelled')),
    settled_at DATE,
    settled_amount REAL,
    settlement_adjustment REAL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_debts_profile ON debts(profile_id);

CREATE TABLE debt_rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    debt_id INTEGER NOT NULL REFERENCES debts(id),
    effective_from DATE NOT NULL,
    annual_rate REAL NOT NULL CHECK (annual_rate >= 0 AND annual_rate <= 100),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (debt_id, effective_from)
);
CREATE INDEX IF NOT EXISTS idx_debt_rates_profile ON debt_rates(profile_id);
CREATE INDEX IF NOT EXISTS idx_debt_rates_debt ON debt_rates(debt_id, effective_from);

CREATE TABLE debt_plan_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    debt_id INTEGER NOT NULL REFERENCES debts(id),
    period_no INTEGER NOT NULL,
    due_date DATE NOT NULL,
    payment_amount REAL NOT NULL,
    principal_amount REAL NOT NULL,
    interest_amount REAL NOT NULL,
    fees_amount REAL NOT NULL DEFAULT 0,
    insurance_amount REAL NOT NULL DEFAULT 0,
    other_amount REAL NOT NULL DEFAULT 0,
    imported_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (debt_id, due_date)
);
CREATE INDEX IF NOT EXISTS idx_debt_plan_entries_profile ON debt_plan_entries(profile_id);
CREATE INDEX IF NOT EXISTS idx_debt_plan_entries_debt ON debt_plan_entries(debt_id, due_date);

CREATE TABLE debt_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    debt_id INTEGER NOT NULL REFERENCES debts(id),
    paid_at DATE NOT NULL,
    amount REAL NOT NULL,
    principal_amount REAL NOT NULL DEFAULT 0,
    interest_amount REAL NOT NULL DEFAULT 0,
    fees_amount REAL NOT NULL DEFAULT 0,
    insurance_amount REAL NOT NULL DEFAULT 0,
    other_amount REAL NOT NULL DEFAULT 0,
    kind TEXT NOT NULL CHECK (kind IN ('regular', 'extra', 'settlement')),
    transaction_id INTEGER REFERENCES transactions(id),
    plan_entry_id INTEGER REFERENCES debt_plan_entries(id),
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_debt_payments_profile ON debt_payments(profile_id);
CREATE INDEX IF NOT EXISTS idx_debt_payments_debt ON debt_payments(debt_id, paid_at);

CREATE TABLE schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    description TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE,
    periodicity_type TEXT NOT NULL CHECK (periodicity_type IN ('ONE_OFF', 'DAILY', 'WEEKLY', 'MONTHLY', 'QUARTERLY', 'ANNUALLY', 'CUSTOM')),
    custom_cron TEXT,
    linked_transaction_id INTEGER REFERENCES transactions(id),
    entity_id INTEGER REFERENCES entities(id),
    currency TEXT REFERENCES currencies(code),
    type TEXT,
    income_category TEXT CHECK (income_category IN ('salary', 'other', 'dividends', 'interest', 'cashback')),
    total_value REAL,
    notes TEXT,
    portfolio_asset_id INTEGER REFERENCES portfolio_assets(id),
    debt_id INTEGER REFERENCES debts(id),
    profile_id INTEGER REFERENCES profiles(id)
);
CREATE INDEX IF NOT EXISTS idx_schedules_profile ON schedules(profile_id);
CREATE INDEX IF NOT EXISTS idx_schedules_debt ON schedules(debt_id);

CREATE TABLE scheduler_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE schedule_occurrences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id INTEGER NOT NULL,
    occurrence_date TEXT NOT NULL,
    transaction_id INTEGER NOT NULL,
    profile_id INTEGER REFERENCES profiles(id),
    FOREIGN KEY (schedule_id) REFERENCES schedules(id),
    FOREIGN KEY (transaction_id) REFERENCES transactions(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_schedule_occurrence ON schedule_occurrences(schedule_id, occurrence_date);
CREATE INDEX IF NOT EXISTS idx_schedule_occurrences_profile ON schedule_occurrences(profile_id);

CREATE TABLE stock_splits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_code TEXT NOT NULL,
    split_date TEXT NOT NULL,
    ratio INTEGER NOT NULL CHECK (ratio >= 2),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (market_code) REFERENCES market_assets(market_code)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_split_year ON stock_splits(market_code, substr(split_date, 1, 4));

CREATE TABLE manual_values (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_asset_id INTEGER NOT NULL REFERENCES portfolio_assets(id),
    value REAL NOT NULL,
    effective_date DATE NOT NULL,
    recorded_at DATETIME NOT NULL DEFAULT (datetime('now')),
    notes TEXT,
    profile_id INTEGER REFERENCES profiles(id),
    UNIQUE(portfolio_asset_id, effective_date)
);
CREATE INDEX IF NOT EXISTS idx_manual_values_profile ON manual_values(profile_id);

CREATE TABLE fiscal_periods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER REFERENCES profiles(id),
    rule_key TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE
);
CREATE INDEX IF NOT EXISTS idx_fiscal_periods_profile ON fiscal_periods(profile_id);

CREATE TABLE tax_bases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ruleset_key TEXT NOT NULL,
    name TEXT NOT NULL,
    computation TEXT NOT NULL CHECK (computation IN ('progressive', 'flat')),
    flat_rate REAL,
    year_start INTEGER,
    liability_id INTEGER REFERENCES tax_liabilities(id)
);

CREATE TABLE tax_base_categories (
    tax_base_id INTEGER NOT NULL REFERENCES tax_bases(id),
    category TEXT NOT NULL CHECK (category IN ('capital_gains', 'dividends', 'interest')),
    PRIMARY KEY (tax_base_id, category)
);

CREATE TABLE tax_base_rates (
    tax_base_id INTEGER NOT NULL REFERENCES tax_bases(id),
    from_amount REAL NOT NULL,
    to_amount REAL,
    rate REAL NOT NULL
);

CREATE TABLE tax_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    ruleset_key TEXT,
    name TEXT NOT NULL,
    rate REAL,
    year_start INTEGER
);

CREATE TABLE tax_liabilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ruleset_key TEXT NOT NULL,
    tax_definition_id INTEGER NOT NULL REFERENCES tax_definitions(id),
    country_code TEXT,
    year_start INTEGER,
    rate REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tax_liabilities_identity
    ON tax_liabilities (ruleset_key, tax_definition_id, COALESCE(country_code, ''), COALESCE(year_start, 0));
CREATE INDEX IF NOT EXISTS idx_tax_bases_liability ON tax_bases(liability_id);

CREATE TABLE broker_fee_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL
);

CREATE TABLE macro_series (
    slug TEXT PRIMARY KEY,
    provider TEXT CHECK (provider IN ('ecb', 'boj', 'bls', 'eurostat', 'fred', 'market-api')),
    name TEXT NOT NULL,
    unit TEXT,
    source_url TEXT,
    update_frequency TEXT,
    last_synced_at DATETIME
);

CREATE TABLE macro_series_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL REFERENCES macro_series(slug),
    obs_date DATE NOT NULL,
    value REAL NOT NULL,
    UNIQUE(slug, obs_date)
);
CREATE INDEX IF NOT EXISTS idx_macro_obs_slug ON macro_series_observations(slug);

CREATE TABLE strategy_targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    effective_from DATE NOT NULL,
    bucket TEXT NOT NULL,
    target_pct REAL NOT NULL CHECK (target_pct >= 0 AND target_pct <= 100),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (profile_id, effective_from, bucket)
);

CREATE TABLE retirement_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    name TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('income_from_capital', 'capital_for_income', 'save_to_capital', 'save_to_income')),
    current_age INTEGER,
    retirement_age INTEGER NOT NULL,
    life_expectancy INTEGER,
    current_savings REAL,
    capital_at_retirement REAL,
    target_monthly_income REAL,
    annual_return REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (profile_id, name)
);
CREATE INDEX IF NOT EXISTS idx_retirement_scenarios_profile ON retirement_scenarios(profile_id);

CREATE TABLE schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);