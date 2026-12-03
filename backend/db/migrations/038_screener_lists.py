"""Screener lists with stable IDs.

Replaces the name-keyed ``screener_symbols``/``screener_sync`` with a
``screener_lists`` table and ``list_id`` references. Existing universe names
are preserved as list names and their symbols/analyses are re-linked.

Idempotent: ``verify`` checks the new tables and columns.
"""

from db.connection import _column_exists, _table_exists

LISTS_DDL = """
    CREATE TABLE IF NOT EXISTS screener_lists (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    )
"""

SYMBOLS_DDL = """
    CREATE TABLE IF NOT EXISTS screener_symbols (
        list_id INTEGER NOT NULL REFERENCES screener_lists(id) ON DELETE CASCADE,
        symbol TEXT NOT NULL,
        fetched_at TEXT,
        analysis TEXT,
        PRIMARY KEY (list_id, symbol)
    )
"""

SYNC_DDL = """
    CREATE TABLE IF NOT EXISTS screener_sync (
        list_id INTEGER PRIMARY KEY REFERENCES screener_lists(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'idle',
        total INTEGER NOT NULL DEFAULT 0,
        done INTEGER NOT NULL DEFAULT 0,
        failed INTEGER NOT NULL DEFAULT 0,
        started_at TEXT,
        finished_at TEXT,
        message TEXT
    )
"""

SYMBOLS_NEW_DDL = SYMBOLS_DDL.replace(
    "CREATE TABLE IF NOT EXISTS screener_symbols",
    "CREATE TABLE IF NOT EXISTS screener_symbols_new",
)
SYNC_NEW_DDL = SYNC_DDL.replace(
    "CREATE TABLE IF NOT EXISTS screener_sync",
    "CREATE TABLE IF NOT EXISTS screener_sync_new",
)


def _has_new_schema(conn) -> bool:
    return (
        _table_exists(conn, "screener_lists")
        and _table_exists(conn, "screener_symbols")
        and _column_exists(conn, "screener_symbols", "list_id")
        and _table_exists(conn, "screener_sync")
        and _column_exists(conn, "screener_sync", "list_id")
    )


def up(conn) -> None:
    if not _table_exists(conn, "screener_lists"):
        conn.execute(LISTS_DDL)
    if _has_new_schema(conn):
        conn.commit()
        return

    with conn:
        conn.execute(
            """INSERT OR IGNORE INTO screener_lists (name, created_at)
               SELECT name, datetime('now') FROM (
                   SELECT universe AS name FROM screener_symbols
                   UNION
                   SELECT universe AS name FROM screener_sync
               )"""
        )
        conn.execute("DROP TABLE IF EXISTS screener_symbols_new")
        conn.execute("DROP TABLE IF EXISTS screener_sync_new")
        conn.execute(SYMBOLS_NEW_DDL)
        conn.execute(SYNC_NEW_DDL)
        conn.execute(
            """INSERT INTO screener_symbols_new (list_id, symbol, fetched_at, analysis)
               SELECT l.id, s.symbol, s.fetched_at, s.analysis
               FROM screener_symbols s JOIN screener_lists l ON l.name = s.universe"""
        )
        conn.execute(
            """INSERT INTO screener_sync_new
                   (list_id, status, total, done, failed, started_at, finished_at, message)
               SELECT l.id, s.status, s.total, s.done, s.failed, s.started_at, s.finished_at, s.message
               FROM screener_sync s JOIN screener_lists l ON l.name = s.universe"""
        )
        conn.execute(
            """INSERT INTO screener_sync_new (list_id, status, total)
               SELECT l.id, 'idle',
                      (SELECT COUNT(*) FROM screener_symbols s WHERE s.universe = l.name)
               FROM screener_lists l
               WHERE l.id NOT IN (SELECT list_id FROM screener_sync_new)"""
        )
        conn.execute("DROP TABLE screener_symbols")
        conn.execute("ALTER TABLE screener_symbols_new RENAME TO screener_symbols")
        conn.execute("DROP TABLE screener_sync")
        conn.execute("ALTER TABLE screener_sync_new RENAME TO screener_sync")


def verify(conn) -> bool:
    if not _has_new_schema(conn):
        return False
    list_columns = {row["name"] for row in conn.execute("PRAGMA table_info(screener_lists)").fetchall()}
    return {"id", "name", "created_at"} <= list_columns
