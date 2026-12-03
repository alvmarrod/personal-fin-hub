"""User-imported screener universes and their cached analyses.

One row per (universe, symbol). The analysis JSON is the compact ``StockAnalysis``
dump computed at sync time. ``screener_sync`` tracks a running refresh.

Idempotent: ``verify`` checks the tables and their columns.
"""

from db.connection import _table_exists

SYMBOLS_DDL = """
    CREATE TABLE IF NOT EXISTS screener_symbols (
        universe TEXT NOT NULL,
        symbol TEXT NOT NULL,
        fetched_at TEXT,
        analysis TEXT,
        PRIMARY KEY (universe, symbol)
    )
"""

SYNC_DDL = """
    CREATE TABLE IF NOT EXISTS screener_sync (
        universe TEXT PRIMARY KEY,
        status TEXT NOT NULL DEFAULT 'idle',
        total INTEGER NOT NULL DEFAULT 0,
        done INTEGER NOT NULL DEFAULT 0,
        failed INTEGER NOT NULL DEFAULT 0,
        started_at TEXT,
        finished_at TEXT,
        message TEXT
    )
"""


def up(conn) -> None:
    if not _table_exists(conn, "screener_symbols"):
        conn.execute(SYMBOLS_DDL)
    if not _table_exists(conn, "screener_sync"):
        conn.execute(SYNC_DDL)
    conn.commit()


def verify(conn) -> bool:
    if not _table_exists(conn, "screener_symbols") or not _table_exists(conn, "screener_sync"):
        return False
    symbol_columns = {row["name"] for row in conn.execute("PRAGMA table_info(screener_symbols)").fetchall()}
    sync_columns = {row["name"] for row in conn.execute("PRAGMA table_info(screener_sync)").fetchall()}
    old_symbols = {"universe", "symbol", "fetched_at", "analysis"} <= symbol_columns
    new_symbols = {"list_id", "symbol", "fetched_at", "analysis"} <= symbol_columns
    sync_fields = {
        "status",
        "total",
        "done",
        "failed",
        "started_at",
        "finished_at",
        "message",
    }
    old_sync = {"universe", *sync_fields} <= sync_columns
    new_sync = {"list_id", *sync_fields} <= sync_columns
    return (old_symbols or new_symbols) and (old_sync or new_sync)
