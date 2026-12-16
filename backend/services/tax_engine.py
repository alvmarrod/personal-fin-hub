"""Data-driven tax engine (§17.7-§17.12).

Reads the versioned catalog (``tax_definitions``, ``tax_liabilities``,
``tax_bases``) plus confirmed ``transaction_taxes`` rows and computes:

  - per-liability annual base tax (progressive brackets or flat rate)
  - per-item computed tax from per-operation liabilities (rate × native)
  - confirmed-vs-computed resolution per definition + country
  - computed and confirmed totals per country

Confirmed taxes are informational: they never reduce the computed annual tax.
There is no automatic double-taxation relief between countries (yet).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from db import queries


class TaxBand:
    """One progressive bracket row (``tax_base_rates``)."""

    def __init__(self, from_amount: float, to_amount: float | None, rate: float):
        self.from_amount = from_amount
        self.to_amount = to_amount
        self.rate = rate


@dataclass(frozen=True)
class TaxDefinitionResult:
    """Per-definition (and liability) resolution on one item (§17.11/§17.12)."""

    tax_definition_id: int
    slug: str
    name: str
    liability_id: int | None = None
    country_code: str | None = None
    computed: float = 0.0
    confirmed: float | None = None


@dataclass(frozen=True)
class ItemTaxResult:
    """Per-item result (§17.12)."""

    transaction_id: int
    category: str
    tax_owed: float
    taxes: list[TaxDefinitionResult] = field(default_factory=list)


@dataclass(frozen=True)
class FiscalYearTaxResult:
    """Internal per-fiscal-year tax computation, independent of the API shape."""

    tax_owed: dict[str, float]
    base: float
    total_tax: float
    total_tax_owed: float
    combined_base: float | None
    has_annual: bool = False
    has_computed: bool = False
    confirmed: dict[str, float] = field(default_factory=dict)  # per-category, display currency
    total_confirmed: float = 0.0
    confirmed_by_country: dict[str | None, float] = field(default_factory=dict)  # display currency
    computed_by_country: dict[str | None, float] = field(default_factory=dict)  # display currency
    per_item: list[ItemTaxResult] = field(default_factory=list)


Convert = Callable[[float, str, datetime], float]


def resolve_tax_base(conn, ruleset_key: str, year: int | None) -> dict | None:
    """Resolve one annual ``tax_bases`` row for *ruleset_key* + *year*.

    Prefers the most recent liability ``year_start <= year``; falls back to a
    legacy (unlinked) base row when no liability is present. Returns None when
    no base is seeded.
    """
    row = conn.execute(
        """SELECT b.id, b.name, b.computation, b.flat_rate, l.ruleset_key, l.year_start,
                  l.country_code, l.tax_definition_id, l.rate, l.id AS liability_id, l.tax_definition_id AS definition_id
           FROM tax_bases b
           JOIN tax_liabilities l ON l.id = b.liability_id
           WHERE l.ruleset_key = ? AND (l.year_start IS NULL OR l.year_start <= ?)
           ORDER BY l.year_start IS NOT NULL DESC, l.year_start DESC, l.id DESC
           LIMIT 1""",
        (ruleset_key, year if year is not None else 10**9),
    ).fetchone()
    if row is not None:
        result = dict(row)
        result["tax_definition_id"] = result.pop("definition_id")
        return result
    legacy = conn.execute(
        """SELECT id, ruleset_key, name, computation, flat_rate, year_start
           FROM tax_bases
           WHERE liability_id IS NULL AND ruleset_key = ?
             AND (year_start IS NULL OR year_start <= ?)
           ORDER BY year_start IS NOT NULL DESC, year_start DESC, id DESC
           LIMIT 1""",
        (ruleset_key, year if year is not None else 10**9),
    ).fetchone()
    return dict(legacy) if legacy is not None else None


def get_base_categories(conn, tax_base_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT category FROM tax_base_categories WHERE tax_base_id = ? ORDER BY category", (tax_base_id,)
    ).fetchall()
    return [r["category"] for r in rows]


def get_base_rates(conn, tax_base_id: int) -> list[TaxBand]:
    rows = conn.execute(
        "SELECT from_amount, to_amount, rate FROM tax_base_rates WHERE tax_base_id = ? ORDER BY from_amount",
        (tax_base_id,),
    ).fetchall()
    return [TaxBand(r["from_amount"], r["to_amount"], r["rate"]) for r in rows]


def get_tax_definitions(conn) -> list[dict]:
    """Tax identities (every definition, including confirmed-only ones)."""
    rows = conn.execute("SELECT * FROM tax_definitions ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def get_tax_liabilities(conn) -> list[dict]:
    """All liability rows joined with their tax definition identity."""
    rows = conn.execute(
        """SELECT l.id AS liability_id, l.ruleset_key, l.tax_definition_id, l.country_code,
                  l.year_start, l.rate, d.slug, d.name
           FROM tax_liabilities l
           JOIN tax_definitions d ON d.id = l.tax_definition_id
           ORDER BY l.id"""
    ).fetchall()
    return [dict(r) for r in rows]


def resolve_tax_liabilities(conn, ruleset_key: str, year: int | None) -> list[dict]:
    """Latest liability version per (definition, country) for a ruleset/year."""
    rows = conn.execute(
        """SELECT l.id AS liability_id, l.ruleset_key, l.tax_definition_id, l.country_code,
                  l.year_start, l.rate, d.slug, d.name
           FROM tax_liabilities l
           JOIN tax_definitions d ON d.id = l.tax_definition_id
           WHERE l.ruleset_key = ?
           ORDER BY l.id""",
        (ruleset_key,),
    ).fetchall()
    latest: dict[tuple[int, str | None], dict] = {}
    for row in rows:
        record = dict(row)
        ys = record.get("year_start")
        if ys is not None and year is not None and ys > year:
            continue
        key = (record["tax_definition_id"], record.get("country_code"))
        current = latest.get(key)
        if current is None or (ys or 0) >= (current.get("year_start") or 0):
            latest[key] = record
    return list(latest.values())


def resolve_annual_liabilities(conn, ruleset_key: str, year: int | None) -> list[dict]:
    """Resolved annual liabilities (liability + base + categories + bands)."""
    out: list[dict] = []
    for liability in resolve_tax_liabilities(conn, ruleset_key, year):
        base = conn.execute(
            """SELECT id, name, computation, flat_rate, liability_id
               FROM tax_bases WHERE liability_id = ? ORDER BY id LIMIT 1""",
            (liability["liability_id"],),
        ).fetchone()
        if base is None:
            continue
        base_row = dict(base)
        out.append(
            {
                "liability_id": liability["liability_id"],
                "tax_definition_id": liability["tax_definition_id"],
                "slug": liability.get("slug"),
                "name": liability.get("name"),
                "country_code": liability.get("country_code"),
                "base": base_row,
                "categories": get_base_categories(conn, base_row["id"]),
                "bands": get_base_rates(conn, base_row["id"]),
            }
        )
    if not out:
        # Transitional fallback for legacy (unlinked) base rows.
        bases = conn.execute(
            """SELECT * FROM tax_bases
               WHERE liability_id IS NULL AND ruleset_key = ?
                 AND (year_start IS NULL OR year_start <= ?)
               ORDER BY year_start IS NOT NULL DESC, year_start DESC, id DESC""",
            (ruleset_key, year if year is not None else 10**9),
        ).fetchall()
        if bases:
            chosen = dict(bases[0])
            out.append(
                {
                    "liability_id": None,
                    "tax_definition_id": None,
                    "slug": None,
                    "name": chosen.get("name"),
                    "country_code": None,
                    "base": chosen,
                    "categories": get_base_categories(conn, chosen["id"]),
                    "bands": get_base_rates(conn, chosen["id"]),
                }
            )
    return out


def get_confirmed_tax_map(conn) -> dict[tuple[int, int], list[dict]]:
    """Map ``(transaction_id, tax_definition_id)`` → confirmed rows (profile-scoped).

    A value is a list because the same definition may be applied to one
    transaction for several countries (e.g. ES and JP foreign withholding).
    """
    rows = conn.execute(
        "SELECT transaction_id, tax_definition_id, country_code, tax_amount, currency FROM transaction_taxes"
        " WHERE tax_definition_id IS NOT NULL" + queries._profile_clause(conn),
        queries._profile_params(conn),
    ).fetchall()
    grouped: dict[tuple[int, int], list[dict]] = {}
    for row in rows:
        grouped.setdefault((row["transaction_id"], row["tax_definition_id"]), []).append(dict(row))
    return grouped


def apply_progressive(range_start: float, range_end: float, bands: list[TaxBand]) -> float:
    """Walk ascending brackets and tax the portion of ``[range_start, range_end)`` in each band."""
    if range_end <= range_start or not bands:
        return 0.0
    tax = 0.0
    for band in sorted(bands, key=lambda b: b.from_amount):
        lo = max(range_start, band.from_amount)
        hi = band.to_amount if band.to_amount is not None else float("inf")
        hi = min(range_end, hi)
        if hi > lo:
            tax += (hi - lo) * band.rate
    return round(tax, 4)


def _legacy_liabilities(definitions: list[dict]) -> list[dict]:
    """Transitional view of old definition columns as per-operation liabilities."""
    out: list[dict] = []
    for definition in definitions:
        rate = definition.get("rate")
        ruleset = definition.get("ruleset_key")
        if rate is None and ruleset is None:
            continue
        out.append(
            {
                "liability_id": None,
                "ruleset_key": ruleset,
                "tax_definition_id": definition["id"],
                "country_code": None,
                "year_start": definition.get("year_start"),
                "rate": rate,
                "slug": definition.get("slug"),
                "name": definition.get("name"),
            }
        )
    return out


def _resolve_item_liabilities(item: dict, liabilities: list[dict]) -> dict[tuple[int, str | None], dict]:
    """Latest applicable liability per (definition, country) for one item."""
    year = item["timestamp"].year if item.get("timestamp") is not None else None
    rule = item.get("fiscal_rule")
    latest: dict[tuple[int, str | None], dict] = {}
    for liability in liabilities:
        liability_rule = liability.get("ruleset_key")
        if liability_rule is not None and liability_rule != rule:
            continue
        ys = liability.get("year_start")
        if ys is not None and year is not None and ys > year:
            continue
        key = (liability["tax_definition_id"], liability.get("country_code"))
        current = latest.get(key)
        if current is None or (ys or 0) >= (current.get("year_start") or 0):
            latest[key] = liability
    return latest


def compute_fiscal_year(
    items: list[dict],
    base: dict | None,
    categories: list[str],
    bands: list[TaxBand],
    definitions: list[dict],
    confirmed: dict[tuple[int, int], list[dict]],
    convert: Convert,
    display_currency: str,
    liabilities: list[dict] | None = None,
    annual_liabilities: list[dict] | None = None,
) -> FiscalYearTaxResult:
    """Compute tax for one fiscal year bucket.

    *items* are the bucket's ``TaxablePnlItem``-shaped dicts (category,
    timestamp, taxable_amount, native_amount, fiscal_rule, currency).
    *base*/*categories*/*bands* keep the legacy single-base path; new callers
    pass *annual_liabilities* resolved per ruleset/year.
    """
    per_item: dict[int, ItemTaxResult] = {}
    effective_liabilities = liabilities if liabilities else _legacy_liabilities(definitions)

    confirmed_by_cat: dict[str, float] = {}
    confirmed_by_country: dict[str | None, float] = {}
    computed_by_country: dict[str | None, float] = {}
    per_op_total = 0.0
    per_op_applied = False

    for item in items:
        resolved = _resolve_item_liabilities(item, effective_liabilities)
        by_definition: dict[int, dict[str | None, dict]] = {}
        for (definition_id, country), resolved_liability in resolved.items():
            by_definition.setdefault(definition_id, {})[country] = resolved_liability

        confirmed_groups: dict[int, dict[str | None, list[dict]]] = {}
        for (tx_id, definition_id), rows in confirmed.items():
            if tx_id != item["transaction_id"]:
                continue
            for row in rows:
                confirmed_groups.setdefault(definition_id, {}).setdefault(row.get("country_code"), []).append(row)

        taxes: list[TaxDefinitionResult] = []
        for definition in definitions:
            definition_id = definition["id"]
            liability_by_country = by_definition.get(definition_id, {})
            rows_by_country = confirmed_groups.get(definition_id, {})
            countries = set(liability_by_country) | set(rows_by_country)
            for country in sorted(countries, key=lambda code: code or ""):
                liability: dict | None = liability_by_country.get(country)
                rate = liability.get("rate") if liability else None
                applies = rate is not None and rate > 0
                computed = round(rate * item["native_amount"], 4) if applies else 0.0
                rows = rows_by_country.get(country, [])
                confirmed_amt: float | None = None
                if rows:
                    confirmed_amt = round(sum(r["tax_amount"] for r in rows), 4)
                    for row in rows:
                        converted = convert(row["tax_amount"], row["currency"], item["timestamp"])
                        confirmed_by_cat[item["category"]] = round(
                            confirmed_by_cat.get(item["category"], 0.0) + converted, 4
                        )
                        confirmed_by_country[country] = round(confirmed_by_country.get(country, 0.0) + converted, 4)
                if applies:
                    per_op_applied = True
                    converted_computed = convert(computed, item["currency"], item["timestamp"])
                    per_op_total += converted_computed
                    computed_by_country[country] = round(computed_by_country.get(country, 0.0) + converted_computed, 4)
                if not applies and not rows:
                    continue
                taxes.append(
                    TaxDefinitionResult(
                        tax_definition_id=definition_id,
                        liability_id=liability.get("liability_id") if liability else None,
                        slug=definition.get("slug") or "",
                        name=definition.get("name") or "",
                        country_code=country,
                        computed=computed,
                        confirmed=confirmed_amt,
                    )
                )
        per_item[item["transaction_id"]] = ItemTaxResult(
            transaction_id=item["transaction_id"],
            category=item["category"],
            tax_owed=0.0,
            taxes=taxes,
        )
    total_confirmed = round(sum(confirmed_by_cat.values()), 4)

    # Annual liabilities: legacy single base or explicit resolved list.
    annual_sources: list[dict] = []
    if annual_liabilities is not None:
        annual_sources = annual_liabilities
    elif base is not None:
        annual_sources = [
            {
                "liability_id": base.get("liability_id"),
                "tax_definition_id": base.get("tax_definition_id"),
                "country_code": None,
                "base": base,
                "categories": categories,
                "bands": bands,
            }
        ]

    tax_owed: dict[str, float] = {}
    annual_total = 0.0
    combined_base: float | None = None
    base_total_sum = 0.0
    annual_by_item: dict[int, float] = {}

    for source in annual_sources:
        source_base = source["base"]
        source_categories = source.get("categories") or []
        source_bands = source.get("bands") or []
        country = source.get("country_code")
        computation = source_base["computation"]
        flat_rate = source_base.get("flat_rate")
        in_base = [i for i in items if i["category"] in source_categories]
        source_base_total = round(sum(i["taxable_amount"] for i in in_base), 4)
        base_total_sum += source_base_total
        source_total = 0.0
        if computation == "progressive":
            running_total = 0.0
            for item in sorted(in_base, key=lambda i: i["timestamp"]):
                item_tax = apply_progressive(running_total, running_total + item["taxable_amount"], source_bands)
                running_total += item["taxable_amount"]
                annual_by_item[item["transaction_id"]] = round(
                    annual_by_item.get(item["transaction_id"], 0.0) + item_tax, 4
                )
                tax_owed[item["category"]] = round(tax_owed.get(item["category"], 0.0) + item_tax, 4)
                source_total = round(source_total + item_tax, 4)
            combined_base = round((combined_base or 0.0) + source_base_total, 4)
        else:
            for item in in_base:
                item_tax = round(item["taxable_amount"] * flat_rate, 4) if flat_rate else 0.0
                annual_by_item[item["transaction_id"]] = round(
                    annual_by_item.get(item["transaction_id"], 0.0) + item_tax, 4
                )
                tax_owed[item["category"]] = round(tax_owed.get(item["category"], 0.0) + item_tax, 4)
                source_total = round(source_total + item_tax, 4)
        annual_total = round(annual_total + source_total, 4)
        computed_by_country[country] = round(computed_by_country.get(country, 0.0) + source_total, 4)

    items_out: list[ItemTaxResult] = []
    for item in items:
        entry = per_item[item["transaction_id"]]
        item_tax = round(annual_by_item.get(item["transaction_id"], 0.0), 4)
        items_out.append(
            ItemTaxResult(
                transaction_id=entry.transaction_id,
                category=entry.category,
                tax_owed=item_tax,
                taxes=entry.taxes,
            )
        )

    total_tax = round(annual_total + per_op_total, 4)
    return FiscalYearTaxResult(
        tax_owed=tax_owed,
        base=round(base_total_sum, 4),
        total_tax=total_tax,
        total_tax_owed=total_tax,
        combined_base=combined_base,
        has_annual=bool(annual_sources),
        has_computed=bool(annual_sources) or per_op_applied,
        confirmed=confirmed_by_cat,
        total_confirmed=total_confirmed,
        confirmed_by_country=confirmed_by_country,
        computed_by_country=computed_by_country,
        per_item=items_out,
    )
