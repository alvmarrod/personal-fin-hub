"""Global market fundamentals cache for the market screener.

One row per market asset. The analysis is derived on request; the table stores
the raw external payload and its fetch time.

Idempotent: ``verify`` checks the table and its columns.
"""

from db.connection import _table_exists

TABLE_DDL = """
    CREATE TABLE IF NOT EXISTS market_fundamentals (
        market_code TEXT PRIMARY KEY REFERENCES market_assets(market_code),
        fetched_at TEXT NOT NULL,
        provider TEXT NOT NULL DEFAULT 'market-api',
        payload TEXT NOT NULL
    )
"""


def up(conn) -> None:
    if not _table_exists(conn, "market_fundamentals"):
        conn.execute(TABLE_DDL)
    conn.commit()


def verify(conn) -> bool:
    if not _table_exists(conn, "market_fundamentals"):
        return False
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(market_fundamentals)").fetchall()}
    return {"market_code", "fetched_at", "provider", "payload"} <= columns
