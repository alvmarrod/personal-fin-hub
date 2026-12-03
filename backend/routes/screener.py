from fastapi import APIRouter, HTTPException

from models import (
    ScreenerImportRequest,
    ScreenerImportResult,
    ScreenerRowsResponse,
    ScreenerSyncStatus,
    ScreenerUniverseInfo,
    StockAnalysis,
)
from services import screener_svc

router = APIRouter(prefix="/screener", tags=["screener"])


@router.get("/universes", response_model=list[ScreenerUniverseInfo])
def list_universes():
    """List the imported screener universes."""
    return screener_svc.list_universes()


@router.post("/universes/{universe}/symbols", response_model=ScreenerImportResult)
def import_symbols(universe: str, body: ScreenerImportRequest):
    """Add tickers to a universe, or replace its whole list."""
    try:
        return screener_svc.import_symbols(universe, body.symbols, replace=body.replace)
    except screener_svc.ScreenerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/universes/{universe}", status_code=204)
def delete_universe(universe: str):
    """Delete a universe and its cached analyses."""
    screener_svc.delete_universe(universe)


@router.get("/universes/{universe}", response_model=ScreenerRowsResponse)
def get_rows(universe: str):
    """Return every row of a universe for client-side filter and sort."""
    try:
        return screener_svc.get_rows(universe)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/universes/{universe}/symbols/{symbol}", response_model=StockAnalysis)
def get_detail(universe: str, symbol: str):
    """Full stored analysis for one symbol."""
    try:
        return screener_svc.get_detail(universe, symbol)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/universes/{universe}/sync", response_model=ScreenerSyncStatus)
def start_sync(universe: str, full: bool = False):
    """Start a background refresh and return the current status."""
    try:
        return screener_svc.start_sync(universe, full=full)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/universes/{universe}/sync", response_model=ScreenerSyncStatus)
def sync_status(universe: str):
    """Poll the refresh progress."""
    try:
        return screener_svc.status(universe)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
