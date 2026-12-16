"""Introduce explicit tax liabilities under each ruleset.

Before this migration the per-operation ``tax_definitions`` rows carried
``ruleset_key``/``rate``/``year_start`` and the annual ``tax_bases`` rows
carried ``ruleset_key``/``name``/``year_start``. Both are moved into a
``tax_liabilities`` row: ruleset + tax definition + country, with an optional
per-operation ``rate`` or a linked annual base.

Existing data is converted in place:

  - one liability per existing tax base, linked from ``tax_bases.liability_id``;
  - one liability per existing ruleset-scoped or rate-bearing definition;
  - generic rate definitions (ruleset NULL) get one liability per built-in
    ruleset, preserving their auto-apply behavior;
  - generic manual definitions (no ruleset, no rate) get no liability and stay
    confirmed-only.

The legacy columns on ``tax_definitions``/``tax_bases`` are kept for
compatibility with older migrations and are ignored by the new engine.
"""

import re

from db.connection import _column_exists, _table_exists

RULESET_COUNTRIES = {"spain": "ES", "japan": "JP"}
BUILTIN_RULESETS = ("spain", "japan", "default", "latest", "none")

_KNOWN_BASE_SLUGS = {
    ("spain", "IRPF sobre el ahorro"): "spain_savings",
    ("default", "IRPF sobre el ahorro"): "default_savings",
    ("japan", "Impuesto de capitales"): "japan_capital",
}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "tax"


def _ensure_definition(conn, slug: str, name: str) -> int:
    row = conn.execute("SELECT id FROM tax_definitions WHERE slug = ?", (slug,)).fetchone()
    if row is not None:
        return int(row["id"])
    cursor = conn.execute("INSERT INTO tax_definitions (slug, name) VALUES (?, ?)", (slug, name))
    return int(cursor.lastrowid)


def _ensure_liability(conn, ruleset_key, definition_id, country_code, year_start, rate) -> int:
    row = conn.execute(
        """SELECT id FROM tax_liabilities
           WHERE ruleset_key = ? AND tax_definition_id = ?
             AND COALESCE(country_code, '') = COALESCE(?, '')
             AND COALESCE(year_start, 0) = COALESCE(?, 0)""",
        (ruleset_key, definition_id, country_code, year_start),
    ).fetchone()
    if row is not None:
        return int(row["id"])
    cursor = conn.execute(
        """INSERT INTO tax_liabilities
               (ruleset_key, tax_definition_id, country_code, year_start, rate)
           VALUES (?, ?, ?, ?, ?)""",
        (ruleset_key, definition_id, country_code, year_start, rate),
    )
    return int(cursor.lastrowid)


def _base_definition_slug(conn, base_row) -> str:
    ruleset = base_row["ruleset_key"]
    name = base_row["name"]
    known = _KNOWN_BASE_SLUGS.get((ruleset, name))
    if known:
        return known
    slug = f"{_slugify(ruleset)}_{_slugify(name)}"
    existing = conn.execute("SELECT slug, name FROM tax_definitions WHERE slug = ?", (slug,)).fetchone()
    if existing is None or existing["name"] == name:
        return slug
    return f"{slug}_{base_row['id']}"


def up(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tax_liabilities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ruleset_key TEXT NOT NULL,
            tax_definition_id INTEGER NOT NULL REFERENCES tax_definitions(id),
            country_code TEXT,
            year_start INTEGER,
            rate REAL
        )
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_tax_liabilities_identity
            ON tax_liabilities (ruleset_key, tax_definition_id,
                                COALESCE(country_code, ''), COALESCE(year_start, 0))
        """
    )
    if _table_exists(conn, "tax_bases") and not _column_exists(conn, "tax_bases", "liability_id"):
        conn.execute("ALTER TABLE tax_bases ADD COLUMN liability_id INTEGER REFERENCES tax_liabilities(id)")
    if _table_exists(conn, "tax_bases"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tax_bases_liability ON tax_bases(liability_id)")

    if _table_exists(conn, "tax_bases") and _column_exists(conn, "tax_bases", "liability_id"):
        bases = conn.execute(
            "SELECT id, ruleset_key, name, year_start FROM tax_bases WHERE liability_id IS NULL ORDER BY id"
        ).fetchall()
        for base in bases:
            definition_id = _ensure_definition(conn, _base_definition_slug(conn, base), base["name"])
            liability_id = _ensure_liability(
                conn,
                base["ruleset_key"],
                definition_id,
                RULESET_COUNTRIES.get(base["ruleset_key"]),
                base["year_start"],
                None,
            )
            conn.execute(
                "UPDATE tax_bases SET liability_id = ? WHERE id = ?",
                (liability_id, base["id"]),
            )

    if _table_exists(conn, "tax_definitions"):
        definitions = conn.execute(
            """SELECT d.id, d.ruleset_key, d.rate, d.year_start
               FROM tax_definitions d
               WHERE (d.ruleset_key IS NOT NULL OR d.rate IS NOT NULL)
                 AND NOT EXISTS (SELECT 1 FROM tax_liabilities l WHERE l.tax_definition_id = d.id)
               ORDER BY d.id"""
        ).fetchall()
        for definition in definitions:
            if definition["ruleset_key"] is not None:
                rulesets = [definition["ruleset_key"]]
                country = RULESET_COUNTRIES.get(definition["ruleset_key"])
            else:
                # A generic rate definition used to auto-apply under any
                # ruleset; create one liability per built-in ruleset to keep it.
                rulesets = list(BUILTIN_RULESETS)
                country = None
            for ruleset in rulesets:
                _ensure_liability(
                    conn,
                    ruleset,
                    definition["id"],
                    country,
                    definition["year_start"],
                    definition["rate"],
                )
    conn.commit()


def verify(conn):
    if not _table_exists(conn, "tax_liabilities"):
        return False
    if _table_exists(conn, "tax_bases") and not _column_exists(conn, "tax_bases", "liability_id"):
        return False
    if _table_exists(conn, "tax_bases"):
        unlinked = conn.execute("SELECT 1 FROM tax_bases WHERE liability_id IS NULL LIMIT 1").fetchone()
        if unlinked is not None:
            return False
    if _table_exists(conn, "tax_definitions"):
        unmigrated = conn.execute(
            """SELECT 1 FROM tax_definitions d
               WHERE (d.ruleset_key IS NOT NULL OR d.rate IS NOT NULL)
                 AND NOT EXISTS (SELECT 1 FROM tax_liabilities l WHERE l.tax_definition_id = d.id)
               LIMIT 1"""
        ).fetchone()
        if unmigrated is not None:
            return False
    return True
