from fastapi import APIRouter, HTTPException

from models import (
    ScreenerImportRequest,
    ScreenerImportResult,
    ScreenerListCreate,
    ScreenerListInfo,
    ScreenerListRename,
    ScreenerRemoveRequest,
    ScreenerRowsResponse,
    ScreenerSymbolsResponse,
    ScreenerSyncStatus,
    StockAnalysis,
)
from services import screener_svc

router = APIRouter(prefix="/screener", tags=["screener"])


@router.get("/lists", response_model=list[ScreenerListInfo])
def list_lists():
    """List the imported screener lists."""
    return screener_svc.list_lists()


@router.post("/lists", response_model=ScreenerListInfo)
def create_list(body: ScreenerListCreate):
    """Create an empty screener list."""
    try:
        return screener_svc.create_list(body.name)
    except screener_svc.ScreenerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.patch("/lists/{list_id}", response_model=ScreenerListInfo)
def rename_list(list_id: int, body: ScreenerListRename):
    """Rename a screener list."""
    try:
        return screener_svc.rename_list(list_id, body.name)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except screener_svc.ScreenerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: int):
    """Delete a screener list and its cached analyses."""
    try:
        screener_svc.delete_list(list_id)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/lists/{list_id}/symbols", response_model=ScreenerSymbolsResponse)
def list_symbols(list_id: int):
    """List the tickers in a list for the management panel."""
    try:
        return screener_svc.list_symbols(list_id)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/lists/{list_id}/symbols", response_model=ScreenerImportResult)
def add_symbols(list_id: int, body: ScreenerImportRequest):
    """Add tickers to a list."""
    try:
        return screener_svc.add_symbols(list_id, body.symbols)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except screener_svc.ScreenerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/lists/{list_id}/symbols/remove", response_model=ScreenerImportResult)
def remove_symbols(list_id: int, body: ScreenerRemoveRequest):
    """Remove several tickers from a list."""
    try:
        return screener_svc.remove_symbols(list_id, body.symbols)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.delete("/lists/{list_id}/symbols/{symbol}", response_model=ScreenerImportResult)
def remove_symbol(list_id: int, symbol: str):
    """Remove one ticker from a list."""
    try:
        return screener_svc.remove_symbols(list_id, [symbol])
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/lists/{list_id}", response_model=ScreenerRowsResponse)
def get_rows(list_id: int):
    """Return every row of a list for client-side filter and sort."""
    try:
        return screener_svc.get_rows(list_id)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/lists/{list_id}/symbols/{symbol}", response_model=StockAnalysis)
def get_detail(list_id: int, symbol: str):
    """Full stored analysis for one symbol."""
    try:
        return screener_svc.get_detail(list_id, symbol)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/lists/{list_id}/sync", response_model=ScreenerSyncStatus)
def start_sync(list_id: int, full: bool = False):
    """Start a background refresh and return the current status."""
    try:
        return screener_svc.start_sync(list_id, full=full)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/lists/{list_id}/sync", response_model=ScreenerSyncStatus)
def sync_status(list_id: int):
    """Poll the refresh progress."""
    try:
        return screener_svc.status(list_id)
    except screener_svc.ScreenerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
