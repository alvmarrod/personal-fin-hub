"""Imported screener universes.

The screener is a broad, exploratory view. A universe is a named ticker list
imported by the user (for example, the S&P 500). A background sync fetches the
provider payload per symbol, derives the same analysis as the watchlist view,
and stores the compact result. The API returns flat rows; filtering and sorting
happen in the browser.
"""

import logging
import re
import threading
import time
from datetime import UTC, datetime, timedelta

from db.connection import get_db
from models import (
    ScreenerImportResult,
    ScreenerRow,
    ScreenerRowsResponse,
    ScreenerSyncStatus,
    ScreenerUniverseInfo,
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

_running: set[str] = set()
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


def _total(conn, universe: str) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM screener_symbols WHERE universe = ?", (universe,)).fetchone()
    return int(row["n"]) if row else 0


def _universe_exists(conn, universe: str) -> bool:
    return (
        _total(conn, universe) > 0
        or conn.execute("SELECT 1 FROM screener_sync WHERE universe = ?", (universe,)).fetchone() is not None
    )


def _status_from_row(row, universe: str, total: int) -> ScreenerSyncStatus:
    if row is None:
        return ScreenerSyncStatus(universe=universe, total=total)
    return ScreenerSyncStatus(
        universe=universe,
        status=row["status"],
        total=max(int(row["total"]), total),
        done=int(row["done"]),
        failed=int(row["failed"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        message=row["message"],
        running=row["status"] == "running",
    )


def status(universe: str) -> ScreenerSyncStatus:
    conn = get_db()
    try:
        total = _total(conn, universe)
        if not _universe_exists(conn, universe):
            raise ScreenerNotFound(f"Screener universe '{universe}' not found")
        row = conn.execute("SELECT * FROM screener_sync WHERE universe = ?", (universe,)).fetchone()
        return _status_from_row(row, universe, total)
    finally:
        conn.close()


def list_universes() -> list[ScreenerUniverseInfo]:
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT universe, COUNT(*) AS total,
                      SUM(CASE WHEN analysis IS NOT NULL THEN 1 ELSE 0 END) AS synced,
                      MAX(fetched_at) AS as_of
               FROM screener_symbols GROUP BY universe ORDER BY universe"""
        ).fetchall()
        sync = {row["universe"]: row for row in conn.execute("SELECT * FROM screener_sync").fetchall()}
        result = []
        for row in rows:
            state = sync.get(row["universe"])
            total = int(row["total"])
            result.append(
                ScreenerUniverseInfo(
                    universe=row["universe"],
                    total=total,
                    synced=int(row["synced"] or 0),
                    status=state["status"] if state else "idle",
                    done=int(state["done"]) if state else 0,
                    failed=int(state["failed"]) if state else 0,
                    started_at=state["started_at"] if state else None,
                    finished_at=state["finished_at"] if state else None,
                    message=state["message"] if state else None,
                )
            )
        return result
    finally:
        conn.close()


def import_symbols(universe: str, raw: str, replace: bool = False) -> ScreenerImportResult:
    name = universe.strip()
    if not name:
        raise ScreenerError("a universe name is required")
    symbols = parse_symbols(raw)
    if not symbols and not replace:
        raise ScreenerError("no valid tickers found")

    conn = get_db()
    try:
        removed = 0
        if replace:
            removed = conn.execute("DELETE FROM screener_symbols WHERE universe = ?", (name,)).rowcount
        added = 0
        for symbol in symbols:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO screener_symbols (universe, symbol) VALUES (?, ?)",
                (name, symbol),
            )
            added += cursor.rowcount
        conn.execute("INSERT OR IGNORE INTO screener_sync (universe) VALUES (?)", (name,))
        conn.execute("UPDATE screener_sync SET total = ? WHERE universe = ?", (_total(conn, name), name))
        conn.commit()
        return ScreenerImportResult(universe=name, added=added, removed=removed, total=_total(conn, name))
    finally:
        conn.close()


def delete_universe(universe: str) -> None:
    conn = get_db()
    try:
        conn.execute("DELETE FROM screener_symbols WHERE universe = ?", (universe,))
        conn.execute("DELETE FROM screener_sync WHERE universe = ?", (universe,))
        conn.commit()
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


def get_rows(universe: str) -> ScreenerRowsResponse:
    conn = get_db()
    try:
        if not _universe_exists(conn, universe):
            raise ScreenerNotFound(f"Screener universe '{universe}' not found")
        rows = conn.execute(
            "SELECT symbol, fetched_at, analysis FROM screener_symbols WHERE universe = ? ORDER BY symbol",
            (universe,),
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
            universe=universe,
            as_of=as_of,
            total=len(items),
            synced=sum(1 for item in items if item.fetched_at),
            rows=items,
        )
    finally:
        conn.close()


def get_detail(universe: str, symbol: str) -> StockAnalysis:
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT analysis FROM screener_symbols WHERE universe = ? AND symbol = ?",
            (universe, symbol),
        ).fetchone()
        if row is None:
            raise ScreenerNotFound(f"Symbol '{symbol}' not found in '{universe}'")
        if not row["analysis"]:
            raise ScreenerNotFound(f"Symbol '{symbol}' has not been synced yet")
        return StockAnalysis.model_validate_json(row["analysis"])
    finally:
        conn.close()


def _mark_running(universe: str) -> None:
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO screener_sync (universe, status, total, done, failed, started_at, finished_at, message)
               VALUES (?, 'running', ?, 0, 0, ?, NULL, NULL)
               ON CONFLICT(universe) DO UPDATE SET
                 status = 'running',
                 total = excluded.total,
                 done = 0,
                 failed = 0,
                 started_at = excluded.started_at,
                 finished_at = NULL,
                 message = NULL""",
            (universe, _total(conn, universe), _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_finished(universe: str, status_value: str, done: int, failed: int, message: str | None) -> None:
    conn = get_db()
    try:
        conn.execute(
            "UPDATE screener_sync SET status = ?, done = ?, failed = ?, finished_at = ?, message = ? WHERE universe = ?",
            (status_value, done, failed, _now_iso(), message, universe),
        )
        conn.commit()
    finally:
        conn.close()


def _run_sync(universe: str, full: bool, pace: float) -> None:
    conn = get_db()
    done = 0
    failed = 0
    last_error: str | None = None
    try:
        rows = conn.execute(
            "SELECT symbol, fetched_at FROM screener_symbols WHERE universe = ? ORDER BY symbol",
            (universe,),
        ).fetchall()
        targets = [row["symbol"] for row in rows if full or not _is_fresh(row["fetched_at"])]
        skipped = len(rows) - len(targets)
        if skipped:
            last_error = f"{skipped} fresh"
        if not targets:
            conn.execute(
                "UPDATE screener_sync SET status = 'done', done = 0, failed = 0, finished_at = ?, message = ? WHERE universe = ?",
                (_now_iso(), last_error, universe),
            )
            conn.commit()
            return

        client = get_market_client()
        if not get_breaker(client.base_url).can_proceed():
            conn.execute(
                "UPDATE screener_sync SET status = 'error', finished_at = ?, message = ? WHERE universe = ?",
                (_now_iso(), "Market API unavailable", universe),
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
                    "UPDATE screener_symbols SET fetched_at = ?, analysis = ? WHERE universe = ? AND symbol = ?",
                    (fetched_at, analysis.model_dump_json(), universe, symbol),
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
                "UPDATE screener_sync SET done = ?, failed = ?, message = ? WHERE universe = ?",
                (done, failed, last_error, universe),
            )
            conn.commit()

        conn.execute(
            "UPDATE screener_sync SET status = ?, done = ?, failed = ?, finished_at = ?, message = ? WHERE universe = ?",
            ("done" if failed == 0 else "error", done, failed, _now_iso(), last_error, universe),
        )
        conn.commit()
    except Exception as exc:  # noqa: BLE001 - report the failure in the status row
        logger.exception("Screener sync failed for %s", universe)
        conn.execute(
            "UPDATE screener_sync SET status = 'error', done = ?, failed = ?, finished_at = ?, message = ? WHERE universe = ?",
            (done, failed, _now_iso(), str(exc), universe),
        )
        conn.commit()
    finally:
        conn.close()
        with _running_guard:
            _running.discard(universe)


@tracked("Screener sync")
def sync_universe(universe: str, full: bool = False, pace: float = DEFAULT_PACE) -> ScreenerSyncStatus:
    """Run one universe synchronously. Used by tests and the scheduler."""
    status(universe)  # raise for an unknown universe
    with _running_guard:
        if universe in _running:
            return status(universe)
        _running.add(universe)
    _mark_running(universe)
    _run_sync(universe, full, pace)
    return status(universe)


def start_sync(universe: str, full: bool = False) -> ScreenerSyncStatus:
    """Start a background refresh and return immediately."""
    status(universe)  # raise for an unknown universe
    with _running_guard:
        if universe in _running:
            return status(universe)
        _running.add(universe)
    _mark_running(universe)
    threading.Thread(
        target=_run_sync,
        args=(universe, full, DEFAULT_PACE),
        daemon=True,
        name=f"screener-sync-{universe}",
    ).start()
    return status(universe)


def sync_all_universes() -> None:
    for info in list_universes():
        try:
            sync_universe(info.universe)
        except ScreenerError:
            logger.exception("Screener sync failed for %s", info.universe)
