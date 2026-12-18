import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from db import queries
from db.connection import _table_exists, get_db, init_db
from routes import (
    analytics,
    backups,
    balance_snapshots,
    broker_fee_definitions,
    currencies,
    debt,
    entities,
    fiscal_exemptions,
    fiscal_periods,
    health,
    market,
    market_assets,
    portfolio_assets,
    prices,
    profiles,
    retirement,
    schedules,
    screener,
    stock_splits,
    strategy,
    tax_bases,
    tax_definitions,
    tax_liabilities,
    transaction_fees,
    transaction_taxes,
    transactions,
    transfers,
    updates,
    version,
)
from routes.deps import require_profile
from scheduler.scheduler import catch_up_missed_fires, init_scheduler, shutdown_scheduler
from services import activity_svc
from services.backup_svc import migration_backups, startup_daily_backup
from services.logging_config import RequestIdMiddleware, setup

setup()
logger = logging.getLogger(__name__)

SEED_CODES = ["USD", "EUR", "JPY"]


def seed_currencies():
    conn = get_db()
    existing = conn.execute("SELECT COUNT(*) FROM currencies").fetchone()[0]
    if existing > 0:
        conn.close()
        return
    ts = datetime.now(UTC)
    for code in SEED_CODES:
        if not queries.code_exists(conn, code):
            queries.create_self_rate(conn, code, ts)
    conn.commit()
    conn.close()
    logger.info("Seeded currencies: %s", ", ".join(SEED_CODES))


def seed_default_profile():
    conn = get_db()
    if _table_exists(conn, "profiles"):
        has_profile = conn.execute("SELECT 1 FROM profiles LIMIT 1").fetchone()
        if not has_profile:
            conn.execute("INSERT INTO profiles (name, password_hash) VALUES ('Default', NULL)")
            conn.commit()
    conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Daily catch-up backup FIRST — before migrations or any other work. When
    # migrations apply later this boot, this file doubles as the pre-migration
    # state.
    daily_ran = startup_daily_backup()
    fresh, applied = init_db()
    migration_backups(fresh, applied, daily_ran)
    seed_currencies()
    seed_default_profile()
    try:
        catch_up_missed_fires()
        init_scheduler()
    except Exception as e:
        logger.warning("Scheduler init skipped: %s", e)
    yield
    shutdown_scheduler()


def api_docs_enabled() -> bool:
    return os.environ.get("ENABLE_API_DOCS", "").strip().lower() in {"1", "true", "yes", "on"}


_docs_url = "/docs" if api_docs_enabled() else None
_redoc_url = "/redoc" if api_docs_enabled() else None
_openapi_url = "/openapi.json" if api_docs_enabled() else None

app = FastAPI(
    title="Personal Fin Hub API",
    lifespan=lifespan,
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    openapi_url=_openapi_url,
)
app.add_middleware(RequestIdMiddleware)


class MaintenanceMiddleware(BaseHTTPMiddleware):
    """Reject normal API traffic while a database restore is in progress.

    The restore needs the process to itself: other writes could reference IDs
    that the restored database no longer has. Backup and health endpoints stay
    reachable so the UI can finish the flow and the probe keeps answering.
    """

    ALLOWED = ("/api/v1/backups", "/api/v1/health")

    async def dispatch(self, request: Request, call_next):
        if activity_svc.in_maintenance() and not request.url.path.startswith(self.ALLOWED):
            return JSONResponse(
                status_code=503,
                content={"detail": "Database restore in progress"},
            )
        return await call_next(request)


app.add_middleware(MaintenanceMiddleware)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


app.add_middleware(SecurityHeadersMiddleware)


class HealthFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        if "/api/v1/health" not in msg:
            return True
        return '" 200' not in msg and '" 304' not in msg


# Silence health check logs in uvicorn.access
uvicorn_logger = logging.getLogger("uvicorn.access")
uvicorn_logger.addFilter(HealthFilter())


app.include_router(health.router, prefix="/api/v1")
app.include_router(updates.router, prefix="/api/v1")
app.include_router(version.router, prefix="/api/v1")
app.include_router(backups.router, prefix="/api/v1")
app.include_router(market.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(screener.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(currencies.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(entities.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(fiscal_exemptions.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(fiscal_periods.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(market_assets.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(portfolio_assets.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(prices.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(retirement.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(profiles.router, prefix="/api/v1")
app.include_router(schedules.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(stock_splits.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(strategy.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(debt.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(transactions.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(tax_bases.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(tax_definitions.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(tax_liabilities.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(transaction_fees.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(transaction_taxes.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(analytics.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(transfers.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(balance_snapshots.router, prefix="/api/v1", dependencies=[Depends(require_profile)])
app.include_router(broker_fee_definitions.router, prefix="/api/v1", dependencies=[Depends(require_profile)])


@app.get("/")
async def root():
    return {"message": "Personal Fin Hub API is running"}
