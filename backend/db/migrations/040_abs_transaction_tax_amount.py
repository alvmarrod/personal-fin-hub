"""Make historical tax amounts absolute.

The tax contract is positive-only: ``transaction_taxes.tax_amount`` is the tax
paid, never a signed statement figure. Earlier rows could be stored negative;
one-time backfill converts them with ``ABS``. New writes are rejected by the
API, so this migration only touches legacy data.

Idempotent: ``verify`` checks that no negative amounts remain.
"""

from db.connection import _table_exists


def up(conn):
    if _table_exists(conn, "transaction_taxes"):
        conn.execute(
            "UPDATE transaction_taxes SET tax_amount = ABS(tax_amount) WHERE tax_amount IS NOT NULL AND tax_amount < 0"
        )
        conn.commit()


def verify(conn):
    if not _table_exists(conn, "transaction_taxes"):
        return True
    return conn.execute("SELECT 1 FROM transaction_taxes WHERE tax_amount < 0 LIMIT 1").fetchone() is None
