import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from models import AssetType, FundamentalsSyncResult, ScreenerCounts, ScreenerItem, ScreenerResponse, StockAnalysis
from routes.market import router
from services.fundamentals_sync_svc import FundamentalsNotFound
from services.screener_svc import ScreenerNotFound

app = FastAPI()
app.include_router(router, prefix="/api/v1")
client = TestClient(app)


def _item() -> ScreenerItem:
    return ScreenerItem(
        market_code="AAPL",
        ticker="AAPL",
        name="Apple Inc.",
        asset_type=AssetType.STOCK,
        currency="USD",
        price=120.0,
        fair_value=142.5,
        margin_of_safety_pct=15.79,
        pe=24.0,
        roe_pct=21.0,
        checklist_score=7,
        checklist_max=8,
        checklist_verdict="strong",
        trend="growing",
        has_fundamentals=True,
    )


def _response() -> ScreenerResponse:
    return ScreenerResponse(
        as_of="2026-12-01T12:00:00+00:00",
        counts=ScreenerCounts(total=1, stocks=1, analysed=1, stale=0),
        items=[_item()],
    )


def _detail() -> StockAnalysis:
    return StockAnalysis(**_item().model_dump())


class MarketScreenerRoutesTest(unittest.TestCase):
    def test_list_route_wins_over_symbol_route(self):
        with patch("routes.market.screener_svc.list_screener", return_value=_response()) as list_screener:
            resp = client.get("/api/v1/market/screener")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["items"][0]["market_code"], "AAPL")
        list_screener.assert_called_once()

    def test_detail(self):
        with patch("routes.market.screener_svc.get_analysis", return_value=_detail()) as get_analysis:
            resp = client.get("/api/v1/market/screener/AAPL")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["market_code"], "AAPL")
        get_analysis.assert_called_once_with("AAPL")

    def test_detail_not_found(self):
        with patch(
            "routes.market.screener_svc.get_analysis",
            side_effect=ScreenerNotFound("missing"),
        ):
            resp = client.get("/api/v1/market/screener/NOPE")
        self.assertEqual(resp.status_code, 404)

    def test_sync(self):
        result = FundamentalsSyncResult(synced=1, skipped=2)
        with patch("routes.market.fundamentals_sync_svc.sync_fundamentals", return_value=result) as sync:
            resp = client.post("/api/v1/market/sync-fundamentals?full=true&pace=1&market_code=AAPL")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["synced"], 1)
        self.assertEqual(sync.call_args.kwargs["market_code"], "AAPL")
        self.assertTrue(sync.call_args.kwargs["full"])

    def test_sync_not_found(self):
        with patch(
            "routes.market.fundamentals_sync_svc.sync_fundamentals",
            side_effect=FundamentalsNotFound("missing"),
        ):
            resp = client.post("/api/v1/market/sync-fundamentals?market_code=NOPE")
        self.assertEqual(resp.status_code, 404)
