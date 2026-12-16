# Plan — Tax Liabilities

**Status**: implemented (migration `041_tax_liabilities`).
**Depends on**: `doc/plans/tax_definitions_engine.md`, `doc/plans/tax_page.md`, `doc/plans/fiscal_rules_pnl_engine.md`.

## Purpose

Make the tax catalog explicit about **liabilities**. A ruleset is a residence regime with three components:

1. a P&L conversion rule (code, `pnl_rules.py`),
2. a fiscal-year start (code),
3. **zero or more tax liabilities** (data).

A tax definition is only a tax identity (`slug`, `name`). A liability binds that identity to a ruleset and a country and carries either a per-operation rate or an annual tax base.

## Model

```sql
tax_definitions (id, slug UNIQUE, name)

tax_liabilities (
  id, ruleset_key, tax_definition_id, country_code, year_start, rate
  UNIQUE (ruleset_key, tax_definition_id, COALESCE(country_code, ''), COALESCE(year_start, 0))
)

tax_bases (id, liability_id, computation, flat_rate)
tax_base_categories (tax_base_id, category)
tax_base_rates (tax_base_id, from_amount, to_amount, rate)
```

A liability is one of:

- **Annual**: has a `tax_bases` row; computed from progressive brackets or a flat rate.
- **Per-operation**: has a `rate`; computed as `rate × item native amount`.
- **Manual**: neither rate nor base; confirmed-only.

`country_code` is the country that receives the liability (`NULL` = not set, used by the `default` ruleset). `year_start` versions the liability; `NULL` applies to all years.

### What is not worldwide or automatic

- The app computes only the liabilities configured for the selected ruleset.
- Foreign-country taxes on specific assets (US withholding, JP withholding/local tax for a Spanish resident, etc.) remain **confirmed-only** definitions with no liability. They are not inferred from asset market or country laws.
- Scenario rulesets like “Spanish in Japan” are not created. The existing residence rulesets stay; foreign obligations can be added manually as liabilities or recorded as confirmed taxes.
- Confirmed taxes are informational: they never reduce the computed annual tax. There is no treaty/credit netting.

## Engine

- Read-time computation; no persisted computed rows.
- Resolve liabilities by ruleset/year (latest version per definition + country).
- Annual bases compute per liability; progressive liabilities attribute brackets chronologically per base.
- Per-operation liabilities compute per item for their ruleset/year and are included in the computed total.
- `total_tax_owed` = all computed liabilities (annual + per-operation).
- Computed API lines carry `liability_id`, `tax_definition_id`, `country_code`.
- Confirmed rows keep `tax_definition_id` + `country_code`; matching to a liability is derived (ruleset + definition + country), not stored.
- The year returns `computed_by_country` and `confirmed_by_country` lists for the Tax view.

## Migration

`041_tax_liabilities`:

- creates `tax_liabilities` and the identity index;
- adds `tax_bases.liability_id`;
- creates a definition + liability for every existing base (`spain_savings` / `default_savings` / `japan_capital` or a slug from the base name) and links the base;
- creates a liability for every ruleset-scoped or rate-bearing definition; generic rate definitions get one liability per built-in ruleset;
- leaves generic manual definitions (`foreign_withholding`, `local_tax`) with no liability.

Legacy columns on `tax_definitions` (`ruleset_key`, `rate`, `year_start`) and `tax_bases` (`ruleset_key`, `name`, `year_start`) remain for compatibility with older migrations and tests. The engine ignores them when liabilities exist and falls back to them only for legacy rows without liabilities.

## UI

- **Settings**: Ruleset cards (Spain, Japan, Default, Legacy, No rule) show conversion behavior, fiscal year start, assigned fiscal periods and their nested liabilities. Each liability shows its country and computation (per-operation rate, annual base, or manual), expands to its base's categories/brackets/flat rate, and offers add/edit/delete-base actions. Tax Definitions are shared identities with usage chips that jump to the owning ruleset; definitions with no liability are marked manual-only. Broker fees remain a separate card.
- **Transaction editor**: all tax definitions are selectable with a country (foreign confirmed-only taxes work under any ruleset). The ruleset filter is removed.
- **Add liability from confirmed tax**: a confirmed tax line without a linked liability shows “Create liability” on the Tax page, prefilled with ruleset (item fiscal rule), definition, country and fiscal year; an identical existing liability is reused.
- **Tax view**: chart stacks computed and confirmed bars by country; expanded years show a Country | Computed | Confirmed table. Rows with no data are omitted.

## Out of scope

- A ruleset catalog with user-editable keys/labels and visible P&L rule/fiscal-year links (UI rework later).
- New scenario rulesets.
- Automatic foreign-country liabilities.
- Netting, treaty limits or foreign-tax credits.
- Persisted computed rows.

## Tests

- Migration backfill and idempotency.
- Liability CRUD (identity, validation, delete cascade to base).
- Engine: annual + per-operation computed totals, `computed_by_country`, derived confirmed matching, manual definitions.
- Frontend helpers (country split, chart datasets), Settings modals, Tax view “Create liability”.
