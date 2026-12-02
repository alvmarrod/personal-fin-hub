"""Named retirement simulation presets.

Profile-scoped input presets. The retirement engine recomputes the results, so
the table never stores them.

Idempotent: ``verify`` checks the table and its columns.
"""

from db.connection import _table_exists

TABLE_DDL = """
    CREATE TABLE IF NOT EXISTS retirement_scenarios (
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
    )
"""

INDEX_DDL = "CREATE INDEX IF NOT EXISTS idx_retirement_scenarios_profile ON retirement_scenarios(profile_id)"


def up(conn) -> None:
    if not _table_exists(conn, "retirement_scenarios"):
        conn.execute(TABLE_DDL)
    conn.execute(INDEX_DDL)
    conn.commit()


def verify(conn) -> bool:
    if not _table_exists(conn, "retirement_scenarios"):
        return False
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(retirement_scenarios)").fetchall()}
    return {
        "profile_id",
        "name",
        "mode",
        "retirement_age",
        "annual_return",
        "created_at",
    } <= columns
