"""Imported screener lists.

The screener is a broad, exploratory view. A list is a named ticker set
imported by the user (for example, the S&P 500). A background sync fetches the
provider payload per symbol, derives the same analysis as the watchlist view,
and stores the compact result. The API returns flat rows; filtering and sorting
happen in the browser.
"""

import logging
import re
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta

from db.connection import get_db
from models import (
    ScreenerImportResult,
    ScreenerListInfo,
    ScreenerRow,
    ScreenerRowsResponse,
    ScreenerSymbolInfo,
    ScreenerSymbolsResponse,
    ScreenerSyncStatus,
    StockAnalysis,
)
from services import analysis_svc
from services.activity_svc import tracked
from services.api_client import (
    MarketAPIError,
    MarketAPINotFound,
    MarketAPIUnavailable,
    get_market_client,
)
from services.api_resilience import get_breaker

logger = logging.getLogger(__name__)

STALE_HOURS = 168.0
MAX_AGE_HOURS = 168.0
DEFAULT_PACE = 2.0
SYMBOL_RE = re.compile(r"^[A-Z0-9^][A-Z0-9._\-=^]{0,19}$")

_running: set[int] = set()
_running_guard = threading.Lock()


class ScreenerError(Exception):
    """Base class for screener failures."""


class ScreenerNotFound(ScreenerError):
    pass


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except (TypeError, ValueError):
        return None


def _is_stale(fetched_at: str | None) -> bool:
    dt = _parse_ts(fetched_at)
    return dt is not None and dt < datetime.now(UTC) - timedelta(hours=STALE_HOURS)


def _is_fresh(fetched_at: str | None) -> bool:
    dt = _parse_ts(fetched_at)
    return dt is not None and dt > datetime.now(UTC) - timedelta(hours=MAX_AGE_HOURS)


def parse_symbols(raw: str) -> list[str]:
    """Parse a pasted ticker list. Invalid tokens are ignored."""
    symbols: list[str] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        for token in re.split(r"[\s,;]+", line.split("#", 1)[0]):
            symbol = token.strip().upper()
            if not symbol or not SYMBOL_RE.match(symbol):
                continue
            if symbol not in seen:
                seen.add(symbol)
                symbols.append(symbol)
    return symbols


def _total(conn, list_id: int) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM screener_symbols WHERE list_id = ?", (list_id,)).fetchone()
    return int(row["n"]) if row else 0


def _synced(conn, list_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM screener_symbols WHERE list_id = ? AND analysis IS NOT NULL",
        (list_id,),
    ).fetchone()
    return int(row["n"]) if row else 0


def _list_row(conn, list_id: int):
    return conn.execute("SELECT id, name FROM screener_lists WHERE id = ?", (list_id,)).fetchone()


def _require_list(conn, list_id: int):
    row = _list_row(conn, list_id)
    if row is None:
        raise ScreenerNotFound(f"Screener list '{list_id}' not found")
    return row


def _list_info(conn, row) -> ScreenerListInfo:
    state = conn.execute("SELECT * FROM screener_sync WHERE list_id = ?", (row["id"],)).fetchone()
    return ScreenerListInfo(
        id=row["id"],
        name=row["name"],
        total=_total(conn, row["id"]),
        synced=_synced(conn, row["id"]),
        status=state["status"] if state else "idle",
        done=int(state["done"]) if state else 0,
        failed=int(state["failed"]) if state else 0,
        started_at=state["started_at"] if state else None,
        finished_at=state["finished_at"] if state else None,
        message=state["message"] if state else None,
    )


def list_lists() -> list[ScreenerListInfo]:
    conn = get_db()
    try:
        rows = conn.execute("SELECT id, name FROM screener_lists ORDER BY name").fetchall()
        return [_list_info(conn, row) for row in rows]
    finally:
        conn.close()


def create_list(name: str) -> ScreenerListInfo:
    clean = name.strip()
    if not clean:
        raise ScreenerError("a list name is required")
    conn = get_db()
    try:
        try:
            cursor = conn.execute(
                "INSERT INTO screener_lists (name, created_at) VALUES (?, ?)",
                (clean, _now_iso()),
            )
        except sqlite3.IntegrityError as exc:
            raise ScreenerError("a list with that name already exists") from exc
        if cursor.lastrowid is None:
            raise ScreenerError("could not create the list")
        list_id = int(cursor.lastrowid)
        conn.execute("INSERT INTO screener_sync (list_id, status, total) VALUES (?, 'idle', 0)", (list_id,))
        conn.commit()
        return _list_info(conn, _list_row(conn, list_id))
    finally:
        conn.close()


def rename_list(list_id: int, name: str) -> ScreenerListInfo:
    clean = name.strip()
    if not clean:
        raise ScreenerError("a list name is required")
    conn = get_db()
    try:
        _require_list(conn, list_id)
        try:
            conn.execute("UPDATE screener_lists SET name = ? WHERE id = ?", (clean, list_id))
        except sqlite3.IntegrityError as exc:
            raise ScreenerError("a list with that name already exists") from exc
        conn.commit()
        return _list_info(conn, _list_row(conn, list_id))
    finally:
        conn.close()


def delete_list(list_id: int) -> None:
    conn = get_db()
    try:
        _require_list(conn, list_id)
        conn.execute("DELETE FROM screener_symbols WHERE list_id = ?", (list_id,))
        conn.execute("DELETE FROM screener_sync WHERE list_id = ?", (list_id,))
        conn.execute("DELETE FROM screener_lists WHERE id = ?", (list_id,))
        conn.commit()
    finally:
        conn.close()


def list_symbols(list_id: int) -> ScreenerSymbolsResponse:
    conn = get_db()
    try:
        _require_list(conn, list_id)
        rows = conn.execute(
            "SELECT symbol, fetched_at, analysis FROM screener_symbols WHERE list_id = ? ORDER BY symbol",
            (list_id,),
        ).fetchall()
        symbols: list[ScreenerSymbolInfo] = []
        for row in rows:
            analysis = None
            if row["analysis"]:
                try:
                    analysis = StockAnalysis.model_validate_json(row["analysis"])
                except ValueError:
                    analysis = None
            symbols.append(
                ScreenerSymbolInfo(
                    symbol=row["symbol"],
                    name=analysis.name if analysis else None,
                    sector=analysis.sector if analysis else None,
                    fetched_at=row["fetched_at"],
                    stale=_is_stale(row["fetched_at"]),
                    has_analysis=analysis is not None,
                )
            )
        return ScreenerSymbolsResponse(list_id=list_id, symbols=symbols)
    finally:
        conn.close()


def add_symbols(list_id: int, raw: str) -> ScreenerImportResult:
    symbols = parse_symbols(raw)
    if not symbols:
        raise ScreenerError("no valid tickers found")
    conn = get_db()
    try:
        _require_list(conn, list_id)
        added = 0
        for symbol in symbols:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO screener_symbols (list_id, symbol) VALUES (?, ?)",
                (list_id, symbol),
            )
            added += cursor.rowcount
        conn.execute("INSERT OR IGNORE INTO screener_sync (list_id) VALUES (?)", (list_id,))
        conn.execute("UPDATE screener_sync SET total = ? WHERE list_id = ?", (_total(conn, list_id), list_id))
        conn.commit()
        return ScreenerImportResult(list_id=list_id, added=added, removed=0, total=_total(conn, list_id))
    finally:
        conn.close()


def remove_symbols(list_id: int, symbols: list[str]) -> ScreenerImportResult:
    clean = list(dict.fromkeys(symbol.strip().upper() for symbol in symbols if symbol and symbol.strip()))
    conn = get_db()
    try:
        _require_list(conn, list_id)
        removed = 0
        if clean:
            placeholders = ", ".join("?" for _ in clean)
            cursor = conn.execute(
                f"DELETE FROM screener_symbols WHERE list_id = ? AND symbol IN ({placeholders})",
                (list_id, *clean),
            )
            removed = cursor.rowcount
            conn.execute(
                "UPDATE screener_sync SET total = ? WHERE list_id = ?",
                (_total(conn, list_id), list_id),
            )
            conn.commit()
        return ScreenerImportResult(list_id=list_id, added=0, removed=removed, total=_total(conn, list_id))
    finally:
        conn.close()


def _row_from_analysis(analysis: StockAnalysis) -> ScreenerRow:
    fundamentals = analysis.fundamentals
    return ScreenerRow(
        market_code=analysis.market_code,
        name=analysis.name,
        sector=analysis.sector,
        currency=analysis.currency,
        price=analysis.price,
        price_growth_1y_pct=analysis.price_growth_1y_pct,
        market_cap=fundamentals.market_cap if fundamentals else None,
        pe=fundamentals.pe if fundamentals else None,
        forward_pe=fundamentals.forward_pe if fundamentals else None,
        peg=fundamentals.peg if fundamentals else None,
        roe_pct=fundamentals.roe_pct if fundamentals else None,
        roic_pct=fundamentals.roic_pct if fundamentals else None,
        debt_to_equity_pct=fundamentals.debt_to_equity_pct if fundamentals else None,
        operating_margin_pct=fundamentals.operating_margin_pct if fundamentals else None,
        profit_margin_pct=fundamentals.profit_margin_pct if fundamentals else None,
        fcf_margin_pct=fundamentals.fcf_margin_pct if fundamentals else None,
        revenue_growth_pct=fundamentals.revenue_growth_pct if fundamentals else None,
        earnings_growth_pct=fundamentals.earnings_growth_pct if fundamentals else None,
        dividend_yield_pct=fundamentals.dividend_yield_pct if fundamentals else None,
        beta=fundamentals.beta if fundamentals else None,
        overall_risk=fundamentals.overall_risk if fundamentals else None,
        recommendation=fundamentals.recommendation if fundamentals else None,
        target_upside_pct=fundamentals.target_upside_pct if fundamentals else None,
        fair_value=analysis.fair_value,
        margin_of_safety_pct=analysis.margin_of_safety_pct,
        checklist_score=analysis.checklist_score,
        checklist_max=analysis.checklist_max,
        checklist_verdict=analysis.checklist_verdict,
        criteria=analysis.criteria,
        trend=analysis.trend,
        trend_metrics={
            key: metric.verdict for key, metric in (analysis.trends.metrics if analysis.trends else {}).items()
        },
        fetched_at=analysis.fetched_at,
        stale=_is_stale(analysis.fetched_at),
    )


def get_rows(list_id: int) -> ScreenerRowsResponse:
    conn = get_db()
    try:
        list_row = _require_list(conn, list_id)
        rows = conn.execute(
            "SELECT symbol, fetched_at, analysis FROM screener_symbols WHERE list_id = ? ORDER BY symbol",
            (list_id,),
        ).fetchall()
        items: list[ScreenerRow] = []
        as_of = None
        for row in rows:
            analysis = None
            if row["analysis"]:
                try:
                    analysis = StockAnalysis.model_validate_json(row["analysis"])
                except ValueError:
                    analysis = None
            if analysis is None:
                items.append(ScreenerRow(market_code=row["symbol"]))
                continue
            items.append(_row_from_analysis(analysis))
            if row["fetched_at"] and (as_of is None or row["fetched_at"] > as_of):
                as_of = row["fetched_at"]
        return ScreenerRowsResponse(
            list_id=list_id,
            list_name=list_row["name"],
            as_of=as_of,
            total=len(items),
            synced=sum(1 for item in items if item.fetched_at),
            rows=items,
        )
    finally:
        conn.close()


def get_detail(list_id: int, symbol: str) -> StockAnalysis:
    conn = get_db()
    try:
        list_row = _require_list(conn, list_id)
        row = conn.execute(
            "SELECT analysis FROM screener_symbols WHERE list_id = ? AND symbol = ?",
            (list_id, symbol),
        ).fetchone()
        if row is None:
            raise ScreenerNotFound(f"Symbol '{symbol}' not found in '{list_row['name']}'")
        if not row["analysis"]:
            raise ScreenerNotFound(f"Symbol '{symbol}' has not been synced yet")
        return StockAnalysis.model_validate_json(row["analysis"])
    finally:
        conn.close()


def _status_from_row(row, list_id: int, name: str, total: int) -> ScreenerSyncStatus:
    if row is None:
        return ScreenerSyncStatus(list_id=list_id, name=name, total=total)
    return ScreenerSyncStatus(
        list_id=list_id,
        name=name,
        status=row["status"],
        total=max(int(row["total"]), total),
        done=int(row["done"]),
        failed=int(row["failed"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        message=row["message"],
        running=row["status"] == "running",
    )


def status(list_id: int) -> ScreenerSyncStatus:
    conn = get_db()
    try:
        list_row = _require_list(conn, list_id)
        total = _total(conn, list_id)
        row = conn.execute("SELECT * FROM screener_sync WHERE list_id = ?", (list_id,)).fetchone()
        return _status_from_row(row, list_id, list_row["name"], total)
    finally:
        conn.close()


def _mark_running(list_id: int) -> None:
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO screener_sync (list_id, status, total, done, failed, started_at, finished_at, message)
               VALUES (?, 'running', ?, 0, 0, ?, NULL, NULL)
               ON CONFLICT(list_id) DO UPDATE SET
                 status = 'running',
                 total = excluded.total,
                 done = 0,
                 failed = 0,
                 started_at = excluded.started_at,
                 finished_at = NULL,
                 message = NULL""",
            (list_id, _total(conn, list_id), _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_finished(list_id: int, status_value: str, done: int, failed: int, message: str | None) -> None:
    conn = get_db()
    try:
        conn.execute(
            "UPDATE screener_sync SET status = ?, done = ?, failed = ?, finished_at = ?, message = ? WHERE list_id = ?",
            (status_value, done, failed, _now_iso(), message, list_id),
        )
        conn.commit()
    finally:
        conn.close()


def _run_sync(list_id: int, full: bool, pace: float) -> None:
    conn = get_db()
    done = 0
    failed = 0
    last_error: str | None = None
    try:
        rows = conn.execute(
            "SELECT symbol, fetched_at FROM screener_symbols WHERE list_id = ? ORDER BY symbol",
            (list_id,),
        ).fetchall()
        targets = [row["symbol"] for row in rows if full or not _is_fresh(row["fetched_at"])]
        skipped = len(rows) - len(targets)
        if skipped:
            last_error = f"{skipped} fresh"
        if not targets:
            conn.execute(
                "UPDATE screener_sync SET status = 'done', done = 0, failed = 0, finished_at = ?, message = ? WHERE list_id = ?",
                (_now_iso(), last_error, list_id),
            )
            conn.commit()
            return

        client = get_market_client()
        if not get_breaker(client.base_url).can_proceed():
            conn.execute(
                "UPDATE screener_sync SET status = 'error', finished_at = ?, message = ? WHERE list_id = ?",
                (_now_iso(), "Market API unavailable", list_id),
            )
            conn.commit()
            return

        for index, symbol in enumerate(targets):
            if index > 0 and pace > 0:
                time.sleep(pace)
            try:
                payload = client.get_all(symbol)
                if not isinstance(payload, dict) or not payload:
                    raise ValueError("empty payload")
                fetched_at = _now_iso()
                growth = analysis_svc.price_growth_1y(payload.get("history"))
                analysis = analysis_svc.analyse_symbol(
                    symbol,
                    payload,
                    price_growth_1y_pct=growth,
                    fetched_at=fetched_at,
                )
                conn.execute(
                    "UPDATE screener_symbols SET fetched_at = ?, analysis = ? WHERE list_id = ? AND symbol = ?",
                    (fetched_at, analysis.model_dump_json(), list_id, symbol),
                )
                done += 1
            except (MarketAPIUnavailable, MarketAPINotFound, MarketAPIError, ValueError) as exc:
                failed += 1
                last_error = str(exc)
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not stop the run
                failed += 1
                last_error = str(exc)
                logger.exception("Screener sync failed for %s", symbol)
            conn.execute(
                "UPDATE screener_sync SET done = ?, failed = ?, message = ? WHERE list_id = ?",
                (done, failed, last_error, list_id),
            )
            conn.commit()

        conn.execute(
            "UPDATE screener_sync SET status = ?, done = ?, failed = ?, finished_at = ?, message = ? WHERE list_id = ?",
            ("done" if failed == 0 else "error", done, failed, _now_iso(), last_error, list_id),
        )
        conn.commit()
    except Exception as exc:  # noqa: BLE001 - report the failure in the status row
        logger.exception("Screener sync failed for list %s", list_id)
        conn.execute(
            "UPDATE screener_sync SET status = 'error', done = ?, failed = ?, finished_at = ?, message = ? WHERE list_id = ?",
            (done, failed, _now_iso(), str(exc), list_id),
        )
        conn.commit()
    finally:
        conn.close()
        with _running_guard:
            _running.discard(list_id)


@tracked("Screener sync")
def sync_list(list_id: int, full: bool = False, pace: float = DEFAULT_PACE) -> ScreenerSyncStatus:
    """Run one list synchronously. Used by tests and the scheduler."""
    status(list_id)  # raise for an unknown list
    with _running_guard:
        if list_id in _running:
            return status(list_id)
        _running.add(list_id)
    _mark_running(list_id)
    _run_sync(list_id, full, pace)
    return status(list_id)


def start_sync(list_id: int, full: bool = False) -> ScreenerSyncStatus:
    """Start a background refresh and return immediately."""
    status(list_id)  # raise for an unknown list
    with _running_guard:
        if list_id in _running:
            return status(list_id)
        _running.add(list_id)
    _mark_running(list_id)
    threading.Thread(
        target=_run_sync,
        args=(list_id, full, DEFAULT_PACE),
        daemon=True,
        name=f"screener-sync-{list_id}",
    ).start()
    return status(list_id)


def sync_all_lists() -> None:
    for info in list_lists():
        try:
            sync_list(info.id)
        except ScreenerError:
            logger.exception("Screener sync failed for list %s", info.id)
