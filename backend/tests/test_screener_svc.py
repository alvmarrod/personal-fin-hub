import sqlite3
import unittest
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


class TestScreenerReads(unittest.TestCase):
    def setUp(self):
        self.db = _db()
        self.patcher = patch("services.screener_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def tearDown(self):
        self.db.real_close()

    def _store(self, symbol="AAPL", growth=20.0):
        analysis = analysis_svc.analyse_symbol(
            symbol,
            _payload(),
            price_growth_1y_pct=growth,
            fetched_at="2026-12-01T12:00:00+00:00",
        )
        self.db.execute(
            "INSERT INTO screener_symbols (universe, symbol, fetched_at, analysis) VALUES (?, ?, ?, ?)",
            ("S&P 500", symbol, "2026-12-01T12:00:00+00:00", analysis.model_dump_json()),
        )
        self.db.execute(
            "INSERT INTO screener_sync (universe, status, total, done, failed) VALUES (?, 'done', 1, 1, 0)",
            ("S&P 500",),
        )
        self.db.commit()
        return analysis

    def test_import_adds_symbols_and_creates_the_sync_row(self):
        result = screener_svc.import_symbols("S&P 500", "AAPL, MSFT")

        self.assertEqual(result.universe, "S&P 500")
        self.assertEqual(result.added, 2)
        self.assertEqual(result.total, 2)
        self.assertEqual(
            [info.universe for info in screener_svc.list_universes()],
            ["S&P 500"],
        )

    def test_import_replace_removes_the_previous_list(self):
        screener_svc.import_symbols("S&P 500", "AAPL, MSFT")
        result = screener_svc.import_symbols("S&P 500", "NVDA", replace=True)

        self.assertEqual(result.added, 1)
        self.assertEqual(result.removed, 2)
        self.assertEqual(result.total, 1)
        self.assertEqual([row.market_code for row in screener_svc.get_rows("S&P 500").rows], ["NVDA"])

    def test_rows_are_flat_and_carry_the_analysis(self):
        self._store()

        response = screener_svc.get_rows("S&P 500")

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

        detail = screener_svc.get_detail("S&P 500", "AAPL")

        self.assertEqual(detail.market_code, "AAPL")
        self.assertEqual(detail.sector, "Technology")
        self.assertIsNotNone(detail.fundamentals)
        assert detail.price_growth_1y_pct is not None
        self.assertAlmostEqual(detail.price_growth_1y_pct, 20.0)

    def test_detail_raises_when_symbol_is_missing(self):
        self._store()
        with self.assertRaises(screener_svc.ScreenerNotFound):
            screener_svc.get_detail("S&P 500", "NOPE")

    def test_delete_universe_removes_rows_and_status(self):
        self._store()
        screener_svc.delete_universe("S&P 500")

        self.assertEqual(screener_svc.list_universes(), [])
        with self.assertRaises(screener_svc.ScreenerNotFound):
            screener_svc.status("S&P 500")


class TestScreenerSync(unittest.TestCase):
    def setUp(self):
        self.db = _db()
        self.patcher = patch("services.screener_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        screener_svc.import_symbols("S&P 500", "AAPL, MSFT")

    def tearDown(self):
        self.db.real_close()

    def test_sync_stores_both_symbols(self):
        with (
            patch("services.screener_svc.get_market_client", return_value=_Client(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_Breaker()),
        ):
            result = screener_svc.sync_universe("S&P 500", pace=0)

        self.assertEqual(result.status, "done")
        self.assertEqual(result.done, 2)
        self.assertEqual(result.failed, 0)
        response = screener_svc.get_rows("S&P 500")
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
            result = screener_svc.sync_universe("S&P 500", pace=0)

        self.assertEqual(result.status, "error")
        self.assertEqual(result.done, 1)
        self.assertEqual(result.failed, 1)
        self.assertIn("boom", result.message)
        rows = {row.market_code: row for row in screener_svc.get_rows("S&P 500").rows}
        self.assertIsNotNone(rows["AAPL"].fetched_at)
        self.assertIsNone(rows["MSFT"].fetched_at)

    def test_sync_skips_fresh_rows(self):
        with (
            patch("services.screener_svc.get_market_client", return_value=_Client(_payload())),
            patch("services.screener_svc.get_breaker", return_value=_Breaker()),
        ):
            screener_svc.sync_universe("S&P 500", pace=0)
            result = screener_svc.sync_universe("S&P 500", pace=0)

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
            result = screener_svc.sync_universe("S&P 500", pace=0)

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

    def test_import_and_read(self):
        resp = self.client.post(
            "/api/v1/screener/universes/S%26P%20500/symbols",
            json={"symbols": "AAPL, MSFT"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["added"], 2)

        resp = self.client.get("/api/v1/screener/universes")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()[0]["universe"], "S&P 500")

    def test_missing_universe_is_404(self):
        resp = self.client.get("/api/v1/screener/universes/NOPE")
        self.assertEqual(resp.status_code, 404)

    def test_empty_import_is_400(self):
        resp = self.client.post(
            "/api/v1/screener/universes/Test/symbols",
            json={"symbols": "!!!"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_sync_unknown_universe_is_404(self):
        resp = self.client.post("/api/v1/screener/universes/NOPE/sync")
        self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
