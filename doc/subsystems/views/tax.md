# View: Tax (`/tax`) + Fiscal Settings

> Taxable P&L per fiscal year and the Settings sections that drive it. Component/design conventions live in `doc/subsystems/UI.md`; calculation semantics in `doc/calculations/finance.md` §16–§17; use cases UC-48–UC-51, UC-56; plan of record `doc/plans/tax_page.md`.

## Tax Page Layout

```text
+----------------------------------------------------------+
| [☰]  Tax              [Ruleset ▾] [USD ▾]                 |  ← Ruleset + display currency selectors
+------------+---------------------------------------------+
|            |  ┌──────────────────────────────┐            |
|            |  │ Tax Reconciliation (bar chart)│            |  ← Owed vs Confirmed per fiscal year
|            |  └──────────────────────────────┘            |
|            |  ⚠ Rate fallback warning (conditional)       |
|            |  ┌──────────────────────────────┐            |
| Tax        |  │ Fiscal-year table             │            |  ← One row per fiscal year
|            |  │ ▶ 2025 ... (expandable)       │            |  ← Expand → per-item detail
|            |  └──────────────────────────────┘            |
|            |  Totals footer                               |
+------------+---------------------------------------------+
```

## Selectors

- **Ruleset** (`spain` / `japan` / `default` / `latest` / `none`): drives both the sell-conversion rules and the fiscal-year start; defaults to the locale-derived rule (`tax.ruleset` placeholder). Changing it reloads the data.
- **Display currency**: shared preference selector; converts all amounts.

## Tax Reconciliation Chart

- Grouped bar chart: one pair of bars per fiscal year — **Computed** (`total_tax_owed`) and **Confirmed** (`total_confirmed`), in the selected display currency.
- Each bar is stacked by country: Computed has one segment for the ruleset country (`spain` → ES, `japan` → JP, otherwise "Not set"); Confirmed has one segment per `confirmed_by_country` entry. A country keeps the same color in both bars; unset is neutral gray.
- X-axis: fiscal year. Y-axis: amount.
- Purely visual — no mismatch warning or tolerance threshold; the fiscal-year table below remains the source of exact figures.
- Data source: existing `GET /analytics/taxable-pnl-extended` fields `fiscal_years[].total_tax_owed` / `fiscal_years[].total_confirmed` — no new endpoint. A fiscal year without a configured `tax_bases` row renders both bars at `0`; the table still shows `-` for that year's per-item `tax_owed`.

## Fiscal-Year Table

One row per fiscal year with columns:

| Column | Content |
|--------|---------|
| Fiscal Year | Expand/collapse toggle (▶/▼) |
| Realized Gains | Taxable gains total (green/red) |
| Dividends | Taxable dividends total (green/red) |
| Total | Combined taxable base |
| Tax Owed | Per-category breakdown rows when the model combines categories (e.g. a ruleset with `tax_bases.computation = 'progressive'`, such as Spain), single value for flat models |
| Sells / Dividends | Item counts |

**Expanded year — country split (above the per-item table):**

| Column | Content |
|--------|---------|
| Country | Localized country name from the country assigned to each tax liability (`computed_by_country`) and/or confirmed taxes (`confirmed_by_country`). "Not set" covers rows with no country. |
| Computed | Sum of computed tax liabilities for that country; `—` when none. |
| Confirmed | `confirmed_by_country` total for that country, or `—`. |

**Expanded year — per-item table:**

| Column | Content |
|--------|---------|
| Date | Item date (`YYYY-MM-DD`) |
| Tax Ruleset | Localized ruleset applied to the row (the row's frozen `fiscal_rule` snapshot, frozen at creation for both sells and dividends) |
| Asset | Ticker, market code, entity name, or `#transaction_id` fallback |
| Category | Localized (`capital_gains`, `dividends`) |
| Native Amount | Gross amount in the item's original currency |
| Display Amount | Plain FX conversion of the native amount at the transaction date (§16.4) |
| Tax Exemption | Linked exemption policy name (e.g. `NISA`) when the row is exempt from tax, else `—` |
| Taxable Amount | Rule-converted (§16.2) then exemption-reduced (§17.4) base in display currency |
| Tax Owed | Computed per item from the ruleset brackets |
| Taxes | Count of applicable `tax_definitions` rows (e.g. "2 taxes"); expands to the per-tax breakdown below |

**Per-item tax breakdown (second-level expansion):**

Expanding an item row shows one line per entry in its `taxes[]` list:

| Column | Content |
|--------|---------|
| Name | `tax_definitions.name` (e.g. "Tasa Tobin", "Foreign withholding", "Local Tax") |
| Country | Localized name of `transaction_taxes.country_code`, or `—` when not set (legacy rows warn in the transaction editor) |
| Computed | Estimated amount (§17.9/§17.11); always a number, `0` for a naive definition with no confirmed override |
| Confirmed | User-entered amount from `transaction_taxes`, or `—` if not entered |

A naive definition (no auto-estimate, e.g. foreign withholding) only appears once the user has confirmed an amount for it — it is never shown as a zero-value row otherwise.

Confirmed taxes are informational: they do not reduce Tax Owed. There is no automatic double-taxation relief between countries.

## Rate-Fallback Warning

Same callout pattern as the Performance page: rendered when the response's `rate_fallbacks` is non-empty (`tax.rateFallbackTitle` / `rateFallbackMsg`).

## API Dependencies

| Endpoint | Purpose |
|----------|---------|
| `GET /analytics/taxable-pnl-extended?display_currency=&locale=&ruleset=` | Fiscal years + per-line items, tax owed, confirmed-vs-computed sources, per-category breakdown |
| `GET /currencies` | Display-currency selector options |

---

## Related Settings Sections (`/settings`)

### Fiscal Rules (periods)

- Lists profile-scoped periods as `rule name` + `start_date — end_date` (or "open ended"), with Edit/Delete actions and an **Add** button opening `FiscalPeriodModal`.
- A period assigns a rule (`Spain` / `Japan` / `Default` / `Legacy` / `No rule`) to a date range. The backend resolves each transaction's rule from the period covering its operation date (sell date, or a dividend's `payment_date` fallback `timestamp`) and freezes it onto the transaction; overlapping ranges are rejected (422).
- Empty state text when no periods exist (all transactions fall back to the profile's `default_fiscal_rule`; if that is also unset, the snapshot is NULL and the read path infers from the locale).

### Default Ruleset

- Single selector persisting `profiles.default_fiscal_rule`. Empty = the profile default is unset; when no period covers the operation date, the snapshot is NULL and the read path infers from the locale (hint shown only when an explicit override is set).

### Tax Bases & Definitions

- Ruleset cards for every ruleset (`spain`, `japan`, `default`, `latest`, `none`) show conversion behavior, fiscal year start, assigned fiscal periods and nested **tax liabilities** (`tax_definition_id`, `country_code`, `year_start`, optional per-operation `rate`).
- Each liability expands to its annual **tax base** (computation, categories, brackets/flat rate) with edit/delete-base actions, or offers Add annual base for a manual liability.
- **Add/Edit** opens a modal per entity: liability (ruleset, definition, country, year start, optional rate; pre-filled when added from a ruleset card); definition (name/slug); base (liability, computation, categories, brackets/flat rate). Deleting a liability removes its base.
- Shared **tax definitions** list usage chips (ruleset · country · computation) that jump to the owning ruleset card; definitions with no liability are marked manual-only.
- No per-profile overrides — the user corrects a specific operation's amount directly on that transaction, never the definition's own rate.
- Seeded liabilities: Spain progressive savings + Tasa Tobin, Japan flat rate, default copy; generic foreign-withholding and local-tax definitions have no liability (confirmed-only). Foreign liabilities are never inferred.
- The applied country on a transaction tax row is chosen per row; computed taxes use the liability's country.
- A confirmed tax line without a linked liability offers **Create liability** on the Tax page, prefilled with ruleset, definition, country and fiscal year.

### Broker Fee Definitions

- CRUD list over `broker_fee_definitions` — named broker or service fees (e.g. "Broker commission", "Transfer fee") whose `id` is stored on `transaction_fees.definition_id`.
- **Add/Edit** opens a modal with a single `name` field. Delete goes through the confirm modal.
- A definition referenced by a `transaction_fees` row cannot be deleted (422); the confirm modal stays open and shows the backend message.

## API Dependencies (Settings)

| Endpoint | Purpose |
|----------|---------|
| `GET/POST/PUT/DELETE /fiscal-periods` | Fiscal rule periods CRUD (overlap-rejecting) |
| `PUT /profiles/{id}` | Persist `default_fiscal_rule` |
| `GET/POST/PUT/DELETE /tax-bases` | Tax base (annual computation) CRUD |
| `GET/POST/PUT/DELETE /tax-definitions` | Per-operation tax/levy definition CRUD |
| `GET/POST/PUT/DELETE /broker-fee-definitions` | Broker fee definition CRUD |
