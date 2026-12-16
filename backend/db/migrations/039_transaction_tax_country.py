"""Country on applied transaction taxes + the Local Tax definition type.

Country belongs to the applied tax, not to the tax definition: the catalog
stays country-agnostic (``foreign_withholding``, ``local_tax``, ``spain_itf``)
and each ``transaction_taxes`` row records the country that levied it. This
lets one dividend carry ES and JP foreign withholding plus a JP local tax.

Existing rows keep ``country_code = NULL`` by design: the app cannot infer the
country from the definition, so the frontend warns and the user sets it.

Also seeds the new generic ``local_tax`` definition (no country, no rate).

Idempotent: ``verify`` checks the column and the seeded definition.
"""

from db.connection import _column_exists, _table_exists

LOCAL_TAX_SLUG = "local_tax"
LOCAL_TAX_NAME = "Local Tax"


def _has_local_tax(conn) -> bool:
    return conn.execute("SELECT 1 FROM tax_definitions WHERE slug = ?", (LOCAL_TAX_SLUG,)).fetchone() is not None


def up(conn):
    if _table_exists(conn, "transaction_taxes") and not _column_exists(conn, "transaction_taxes", "country_code"):
        conn.execute("ALTER TABLE transaction_taxes ADD COLUMN country_code TEXT")
    if _table_exists(conn, "tax_definitions") and not _has_local_tax(conn):
        conn.execute(
            "INSERT INTO tax_definitions (slug, ruleset_key, name, rate) VALUES (?, NULL, ?, NULL)",
            (LOCAL_TAX_SLUG, LOCAL_TAX_NAME),
        )
    conn.commit()


def verify(conn):
    column_ok = not _table_exists(conn, "transaction_taxes") or _column_exists(
        conn, "transaction_taxes", "country_code"
    )
    return column_ok and _table_exists(conn, "tax_definitions") and _has_local_tax(conn)
