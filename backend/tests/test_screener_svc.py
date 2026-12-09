import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from db.connection import ProfileScopedConnection
from services import analysis_svc, screener_svc
from services.api_client import MarketAPIError

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"
YEARS = ["2021-09-30", "2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]


def _payload() -> dict:
    return {
        "info": {
            "trailingEps": 5,
            "trailingPE": 24,
            "earningsGrowth": 0.10,
            "revenueGrowth": 0.08,
            "returnOnEquity": 0.20,
            "debtToEquity": 30,
            "profitMargins": 0.12,
            "operatingMargins": 0.18,
            "pegRatio": 2.4,
            "overallRisk": 4,
            "freeCashflow": 18,
            "currentPrice": 120,
            "currency": "USD",
            "longName": "Test Inc.",
            "shortName": "Test",
            "sector": "Technology",
            "recommendationKey": "buy",
            "targetMeanPrice": 135,
            "beta": 1.1,
        },
        "financials": {
            "Total Revenue": dict(zip(YEARS, [100, 112, 126, 139, 154], strict=False)),
            "Net Income": dict(zip(YEARS, [12, 14, 15, 18, 21], strict=False)),
            "Operating Income": {YEARS[-1]: 40},
            "Tax Provision": {YEARS[-1]: 10},
            "Pretax Income": {YEARS[-1]: 40},
        },
        "balance_sheet": {
            "Total Stockholder Equity": dict(zip(YEARS, [66.67, 73.68, 81.08, 90, 100], strict=False)),
            "Total Debt": {YEARS[-1]: 30},
            "Cash And Cash Equivalents": {YEARS[-1]: 20},
            "Invested Capital": {YEARS[-1]: 200},
        },
        "cashflow": {"Free Cash Flow": dict(zip(YEARS, [9, 11, 12, 15, 18], strict=False))},
        "dividends": {YEARS[-1]: 1.2},
        "history": {
            "2025-12-02 00:00:00+00:00": {"Close": 100},
            "2026-12-02 00:00:00+00:00": {"Close": 120},
        },
    }


class _KeepOpenConnection(ProfileScopedConnection):
    """The service closes its connections; the shared test DB must stay open."""

    def close(self) -> None:
        pass

    def real_close(self) -> None:
        super().close()


def _db() -> _KeepOpenConnection:
    conn: _KeepOpenConnection = sqlite3.connect(":memory:", factory=_KeepOpenConnection, check_same_thread=False)
    conn.profile_id = 1
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    return conn


class _Client:
    base_url = "http://fake"

    def __init__(self, payload: dict):
        self.payload = payload

    def get_all(self, symbol: str) -> dict:
        return self.payload


class _Breaker:
    def can_proceed(self) -> bool:
        return True


class TestParseSymbols(unittest.TestCase):
    def test_accepts_valid_tickers_and_ignores_noise(self):
        raw = "aapl, msft\nBRK-B; 8001.T\n^GSPC\n# not a ticker!\n$$$"

        self.assertEqual(
            screener_svc.parse_symbols(raw),
            ["AAPL", "MSFT", "BRK-B", "8001.T", "^GSPC"],
        )

    def test_deduplicates(self):
        self.assertEqual(screener_svc.parse_symbols("AAPL aapl AAPL"), ["AAPL"])

    def test_rejects_empty_and_invalid(self):
        self.assertEqual(screener_svc.parse_symbols("!!!\n!!! ="), [])


class TestScreenerLists(unittest.TestCase):
    def setUp(self):
        self.db = _db()
        self.patcher = patch("services.screener_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.list_id = screener_svc.create_list("S&P 500").id

    def tearDown(self):
        self.db.real_close()

    def _store(self, symbol="AAPL", growth=20.0):
        fetched_at = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        analysis = analysis_svc.analyse_symbol(
            symbol,
            _payload(),
            price_growth_1y_pct=growth,
            fetched_at=fetched_at,
        )
        self.db.execute(
            "INSERT INTO screener_symbols (list_id, symbol, fetched_at, analysis) VALUES (?, ?, ?, ?)",
            (self.list_id, symbol, fetched_at, analysis.model_dump_json()),
        )
        self.db.execute(
            "UPDATE screener_sync SET status = 'done', total = 1, done = 1 WHERE list_id = ?",
            (self.list_id,),
        )
        self.db.commit()
        return analysis

    def test_create_list_creates_an_empty_list_and_sync_row(self):
        lists = screener_svc.list_lists()

        self.assertEqual(len(lists), 1)
        self.assertEqual(lists[0].id, self.list_id)
        self.assertEqual(lists[0].name, "S&P 500")
        self.assertEqual(lists[0].total, 0)
        self.assertEqual(lists[0].status, "idle")

    def test_rename_list_keeps_the_id(self):
        renamed = screener_svc.rename_list(self.list_id, "US large caps")

        self.assertEqual(renamed.id, self.list_id)
        self.assertEqual(renamed.name, "US large caps")
        self.assertEqual(screener_svc.list_lists()[0].name, "US large caps")

    def test_duplicate_list_name_is_rejected(self):
        with self.assertRaises(screener_svc.ScreenerError):
            screener_svc.create_list("S&P 500")

    def test_add_and_remove_symbols(self):
        added = screener_svc.add_symbols(self.list_id, "AAPL, MSFT")
        self.assertEqual(added.list_id, self.list_id)
        self.assertEqual(added.added, 2)
        self.assertEqual(added.total, 2)

        removed = screener_svc.remove_symbols(self.list_id, ["MSFT"])
        self.assertEqual(removed.removed, 1)
        self.assertEqual(removed.total, 1)
        self.assertEqual([row.market_code for row in screener_svc.get_rows(self.list_id).rows], ["AAPL"])

    def test_list_symbols_reports_names_and_sync_state(self):
        self._store()

        response = screener_svc.list_symbols(self.list_id)

        self.assertEqual(response.list_id, self.list_id)
        self.assertEqual(len(response.symbols), 1)
        symbol = response.symbols[0]
        self.assertEqual(symbol.symbol, "AAPL")
        self.assertEqual(symbol.name, "Test")
        self.assertEqual(symbol.sector, "Technology")
        self.assertTrue(symbol.has_analysis)
        self.assertFalse(symbol.stale)

    def test_rows_are_flat_and_carry_the_analysis(self):
        self._store()

        response = screener_svc.get_rows(self.list_id)

        self.assertEqual(response.list_id, self.list_id)
        self.assertEqual(response.list_name, "S&P 500")
        self.assertEqual(response.total, 1)
        self.assertEqual(response.synced, 1)
        row = response.rows[0]
        self.assertEqual(row.market_code, "AAPL")
        self.assertEqual(row.sector, "Technology")
        assert row.pe is not None
        assert row.operating_margin_pct is not None
        assert row.peg is not None
        assert row.price_growth_1y_pct is not None
        self.assertAlmostEqual(row.pe, 24.0)
        self.assertAlmostEqual(row.operating_margin_pct, 18.0)
        self.assertAlmostEqual(row.peg, 2.4)
        self.assertEqual(row.overall_risk, 4)
        self.assertAlmostEqual(row.price_growth_1y_pct, 20.0)
        self.assertEqual(row.recommendation, "buy")
        self.assertEqual(
            {criterion.key for criterion in row.criteria},
            {
                "roe",
                "roic",
                "debt_to_equity",
                "profit_margin",
                "free_cashflow",
                "growth",
                "margin_of_safety",
                "forward_pe",
            },
        )
        self.assertEqual(len(row.trend_metrics), 5)
        self.assertEqual(row.trend_metrics["revenue"], "growing")
        self.assertEqual(row.trend_metrics["roe"], "improving")

    def test_detail_returns_the_stored_analysis(self):
        self._store()

        detail = screener_svc.get_detail(self.list_id, "AAPL")

        self.assertEqual(detail.market_code, "AAPL")
        self.assertEqual(detail.sector, "Technology")
        self.assertIsNotNone(detail.fundamentals)
        assert detail.price_growth_1y_pct is not None
        self.assertAlmostEqual(detail.price_growth_1y_pct, 20.0)

    def test_detail_raises_when_symbol_is_missing(self):
        self._store()
        with self.assertRaises(screener_svc.ScreenerNotFound):
            screener_svc.get_detail(self.list_id, "NOPE")

    def test_delete_list_removes_rows_and_status(self):
        self._store()
        screener_svc.delete_list(self.list_id)

        self.assertEqual(screener_svc.list_lists(), [])
        with self.assertRaises(screener_svc.ScreenerNotFound):
            screener_svc.status(self.list_id)


class TestScreenerSync(unittest.TestCase):
    def setUp(self):
        self.db = _db()
        self.patcher = patch("services.screener_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.list_id = screener_svc.create_list("S&P 500").id
        screener_svc.add_symbols(self.list_id, "AAPL, MSFT")

    def tearDown(self):
        self.db.real_close()

    def test_sync_stores_both_symbols(self):
        with (
            patch("services.screener_svc.get_market_client", return_value=_Client(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_Breaker()),
        ):
            result = screener_svc.sync_list(self.list_id, pace=0)

        self.assertEqual(result.list_id, self.list_id)
        self.assertEqual(result.status, "done")
        self.assertEqual(result.done, 2)
        self.assertEqual(result.failed, 0)
        response = screener_svc.get_rows(self.list_id)
        self.assertEqual(response.synced, 2)
        self.assertTrue(all(row.fetched_at for row in response.rows))
        assert response.rows[0].price_growth_1y_pct is not None
        self.assertAlmostEqual(response.rows[0].price_growth_1y_pct, 20.0)

    def test_sync_keeps_going_after_one_symbol_fails(self):
        class _FailingClient(_Client):
            def get_all(self, symbol: str) -> dict:
                if symbol == "MSFT":
                    raise MarketAPIError("boom")
                return self.payload

        with (
            patch("services.screener_svc.get_market_client", return_value=_FailingClient(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_Breaker()),
        ):
            result = screener_svc.sync_list(self.list_id, pace=0)

        self.assertEqual(result.status, "error")
        self.assertEqual(result.done, 1)
        self.assertEqual(result.failed, 1)
        self.assertIn("boom", result.message)
        rows = {row.market_code: row for row in screener_svc.get_rows(self.list_id).rows}
        self.assertIsNotNone(rows["AAPL"].fetched_at)
        self.assertIsNone(rows["MSFT"].fetched_at)

    def test_sync_skips_fresh_rows(self):
        with (
            patch("services.screener_svc.get_market_client", return_value=_Client(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_Breaker()),
        ):
            screener_svc.sync_list(self.list_id, pace=0)
            result = screener_svc.sync_list(self.list_id, pace=0)

        self.assertEqual(result.status, "done")
        self.assertEqual(result.done, 0)
        self.assertIn("fresh", result.message)

    def test_breaker_open_stops_the_run(self):
        class _OpenBreaker:
            def can_proceed(self) -> bool:
                return False

        with (
            patch("services.screener_svc.get_market_client", return_value=_Client(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_OpenBreaker()),
        ):
            result = screener_svc.sync_list(self.list_id, pace=0)

        self.assertEqual(result.status, "error")
        self.assertIn("unavailable", result.message)

    def test_price_growth_uses_the_closest_one_year_point(self):
        history = {
            "2025-12-02 00:00:00+00:00": {"Close": 100},
            "2026-06-01 00:00:00+00:00": {"Close": 130},
            "2026-12-02 00:00:00+00:00": {"Close": 120},
        }

        growth = analysis_svc.price_growth_1y(history)
        assert growth is not None
        self.assertAlmostEqual(growth, 20.0)

    def test_price_growth_ignores_invalid_points(self):
        history = {
            "2025-12-02 00:00:00+00:00": {"Close": None},
            "2026-12-02 00:00:00+00:00": {"Close": 120},
        }

        self.assertIsNone(analysis_svc.price_growth_1y(history))


class TestScreenerRoutes(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from routes.screener import router

        self.db = _db()
        self.patcher = patch("services.screener_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        self.client = TestClient(app)

    def tearDown(self):
        self.db.real_close()

    def test_create_add_and_read(self):
        resp = self.client.post("/api/v1/screener/lists", json={"name": "S&P 500"})
        self.assertEqual(resp.status_code, 200)
        list_id = resp.json()["id"]

        resp = self.client.post(f"/api/v1/screener/lists/{list_id}/symbols", json={"symbols": "AAPL, MSFT"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["added"], 2)

        resp = self.client.get("/api/v1/screener/lists")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()[0]["name"], "S&P 500")
        self.assertEqual(resp.json()[0]["total"], 2)

    def test_rename_and_delete(self):
        list_id = self.client.post("/api/v1/screener/lists", json={"name": "Old"}).json()["id"]
        resp = self.client.patch(f"/api/v1/screener/lists/{list_id}", json={"name": "New"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["name"], "New")

        resp = self.client.delete(f"/api/v1/screener/lists/{list_id}")
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/screener/lists").json(), [])

    def test_remove_one_and_many(self):
        list_id = self.client.post("/api/v1/screener/lists", json={"name": "Test"}).json()["id"]
        self.client.post(f"/api/v1/screener/lists/{list_id}/symbols", json={"symbols": "AAPL, MSFT, NVDA"})

        resp = self.client.delete(f"/api/v1/screener/lists/{list_id}/symbols/MSFT")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["removed"], 1)

        resp = self.client.post(
            f"/api/v1/screener/lists/{list_id}/symbols/remove",
            json={"symbols": ["AAPL"]},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["removed"], 1)
        self.assertEqual(resp.json()["total"], 1)

    def test_missing_list_is_404(self):
        self.assertEqual(self.client.get("/api/v1/screener/lists/999").status_code, 404)
        self.assertEqual(self.client.post("/api/v1/screener/lists/999/sync").status_code, 404)

    def test_empty_import_is_400(self):
        list_id = self.client.post("/api/v1/screener/lists", json={"name": "Test"}).json()["id"]
        resp = self.client.post(f"/api/v1/screener/lists/{list_id}/symbols", json={"symbols": "!!!"})
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
