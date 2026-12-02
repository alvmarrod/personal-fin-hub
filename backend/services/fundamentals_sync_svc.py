"""Fetch and cache the fundamentals payload for the market screener.

The external Market API returns every block the analysis needs in one request
per ticker. This service paces the calls, skips fresh cache rows, and stores the
raw payload. It never computes the analysis; ``screener_svc`` does that on read.
"""

import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta

from db import queries
from db.connection import get_db
from models import FundamentalsSyncError, FundamentalsSyncResult
from services.activity_svc import tracked
from services.api_client import (
    MarketAPIError,
    MarketAPINotFound,
    MarketAPIUnavailable,
    get_market_client,
)
from services.api_resilience import get_breaker

logger = logging.getLogger(__name__)

PAYLOAD_BLOCKS = ("info", "financials", "balance_sheet", "cashflow", "dividends")
DEFAULT_MAX_AGE_HOURS = 168.0

_sync_lock = threading.Lock()


class FundamentalsError(Exception):
    """Base class for fundamentals sync failures."""


class FundamentalsNotFound(FundamentalsError):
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


def _is_fresh(fetched_at: str | None, max_age_hours: float) -> bool:
    dt = _parse_ts(fetched_at)
    if dt is None:
        return False
    return dt > datetime.now(UTC) - timedelta(hours=max_age_hours)


def _payload(data: dict) -> dict:
    return {key: data[key] for key in PAYLOAD_BLOCKS if data.get(key) is not None}


def _targets(conn, full: bool, max_age_hours: float, market_code: str | None) -> tuple[list[str], int]:
    """Return the market codes to fetch and the number of skipped stocks."""
    if market_code:
        asset = queries.get_market_asset(conn, market_code)
        if asset is None:
            raise FundamentalsNotFound(f"Market asset '{market_code}' not found")
        if asset["asset_type"] != "STOCK":
            return [], 1
        cached = queries.get_market_fundamentals(conn, market_code)
        if not full and cached and _is_fresh(cached["fetched_at"], max_age_hours):
            return [], 1
        return [market_code], 0

    rows = conn.execute(
        """SELECT ma.market_code, mf.fetched_at
           FROM market_assets ma
           LEFT JOIN market_fundamentals mf ON mf.market_code = ma.market_code
           WHERE ma.asset_type = 'STOCK'
           ORDER BY ma.market_code"""
    ).fetchall()
    codes = []
    skipped = 0
    for row in rows:
        if not full and _is_fresh(row["fetched_at"], max_age_hours):
            skipped += 1
            continue
        codes.append(row["market_code"])
    return codes, skipped


@tracked("Fundamentals sync")
def sync_fundamentals(
    full: bool = False,
    pace: float = 2.0,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    market_code: str | None = None,
) -> FundamentalsSyncResult:
    """Fetch and cache the fundamentals payload for stock market assets."""
    if not _sync_lock.acquire(blocking=False):
        return FundamentalsSyncResult(busy=True)

    try:
        conn = get_db()
        codes, skipped = _targets(conn, full, max_age_hours, market_code)
        if not codes:
            return FundamentalsSyncResult(synced=0, skipped=skipped)

        client = get_market_client()
        if not get_breaker(client.base_url).can_proceed():
            return FundamentalsSyncResult(
                synced=0,
                skipped=skipped + len(codes),
                circuit_open=True,
            )

        synced = 0
        errors: list[FundamentalsSyncError] = []
        for index, code in enumerate(codes):
            if index > 0 and pace > 0:
                time.sleep(pace)

            try:
                data = client.get_all(code)
            except (MarketAPIUnavailable, MarketAPINotFound, MarketAPIError) as exc:
                errors.append(FundamentalsSyncError(market_code=code, error=str(exc)))
                continue

            payload = _payload(data)
            if not payload:
                errors.append(FundamentalsSyncError(market_code=code, error="empty payload"))
                continue

            queries.upsert_market_fundamentals(
                conn,
                code,
                _now_iso(),
                json.dumps(payload),
                "market-api",
            )
            synced += 1

        conn.commit()
        return FundamentalsSyncResult(synced=synced, skipped=skipped, errors=errors)
    finally:
        _sync_lock.release()
