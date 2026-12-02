import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from db.connection import ProfileScopedConnection
from services import fundamentals_sync_svc
from services.api_client import MarketAPIError

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"


def in_memory_db() -> ProfileScopedConnection:
    conn: ProfileScopedConnection = sqlite3.connect(
        ":memory:", factory=ProfileScopedConnection, check_same_thread=False
    )
    conn.profile_id = 1
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute("INSERT INTO profiles (id, name) VALUES (1, 'Default')")
    for code, asset_type in (("AAPL", "STOCK"), ("MSFT", "STOCK"), ("VOO", "ETF")):
        conn.execute(
            "INSERT INTO market_assets (market_code, asset_type, currency_code, name) VALUES (?, ?, 'USD', ?)",
            (code, asset_type, code),
        )
    conn.commit()
    return conn


def payload() -> dict:
    return {
        "info": {"longName": "Test", "trailingEps": 5},
        "financials": {"Total Revenue": {"2025-09-30": 100}},
        "balance_sheet": {"Total Stockholder Equity": {"2025-09-30": 50}},
        "cashflow": {"Free Cash Flow": {"2025-09-30": 10}},
        "dividends": {"2025-09-30": 1.0},
        "history": {"2025-09-30": {"Close": 100}},
    }


class TestFundamentalsSync(unittest.TestCase):
    def setUp(self):
        self.db = in_memory_db()
        self.db_patcher = patch("services.fundamentals_sync_svc.get_db", return_value=self.db)
        self.db_patcher.start()
        self.addCleanup(self.db_patcher.stop)

        self.client = MagicMock()
        self.client.base_url = "http://test"
        self.client.get_all.return_value = payload()
        self.client_patcher = patch("services.fundamentals_sync_svc.get_market_client", return_value=self.client)
        self.client_patcher.start()
        self.addCleanup(self.client_patcher.stop)

        self.breaker = MagicMock()
        self.breaker.can_proceed.return_value = True
        self.breaker_patcher = patch("services.fundamentals_sync_svc.get_breaker", return_value=self.breaker)
        self.breaker_patcher.start()
        self.addCleanup(self.breaker_patcher.stop)

        self.sleep_patcher = patch("services.fundamentals_sync_svc.time.sleep")
        self.sleep_mock = self.sleep_patcher.start()
        self.addCleanup(self.sleep_patcher.stop)

    def tearDown(self):
        self.db.close()

    def test_syncs_every_stock_and_skips_other_types(self):
        result = fundamentals_sync_svc.sync_fundamentals()

        self.assertEqual(result.synced, 2)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(result.errors, [])
        self.assertEqual(self.client.get_all.call_count, 2)
        self.assertEqual({call.args[0] for call in self.client.get_all.call_args_list}, {"AAPL", "MSFT"})
        self.assertEqual(self.sleep_mock.call_count, 1)

        stored = json.loads(
            self.db.execute("SELECT payload FROM market_fundamentals WHERE market_code = 'AAPL'").fetchone()["payload"]
        )
        self.assertIn("info", stored)
        self.assertIn("financials", stored)
        self.assertNotIn("history", stored)

    def test_skips_fresh_rows(self):
        fundamentals_sync_svc.sync_fundamentals()
        self.client.get_all.reset_mock()

        result = fundamentals_sync_svc.sync_fundamentals()

        self.assertEqual(result.synced, 0)
        self.assertEqual(result.skipped, 2)
        self.client.get_all.assert_not_called()

    def test_full_refresh_ignores_freshness(self):
        fundamentals_sync_svc.sync_fundamentals()
        self.client.get_all.reset_mock()

        result = fundamentals_sync_svc.sync_fundamentals(full=True)

        self.assertEqual(result.synced, 2)
        self.assertEqual(self.client.get_all.call_count, 2)

    def test_single_asset(self):
        result = fundamentals_sync_svc.sync_fundamentals(market_code="AAPL")

        self.assertEqual(result.synced, 1)
        self.client.get_all.assert_called_once_with("AAPL")

    def test_single_non_stock_is_skipped(self):
        result = fundamentals_sync_svc.sync_fundamentals(market_code="VOO")

        self.assertEqual(result.synced, 0)
        self.assertEqual(result.skipped, 1)
        self.client.get_all.assert_not_called()

    def test_unknown_asset(self):
        with self.assertRaises(fundamentals_sync_svc.FundamentalsNotFound):
            fundamentals_sync_svc.sync_fundamentals(market_code="NOPE")

    def test_per_item_error_does_not_stop_the_run(self):
        def get_all(code):
            if code == "MSFT":
                raise MarketAPIError("boom")
            return payload()

        self.client.get_all.side_effect = get_all

        result = fundamentals_sync_svc.sync_fundamentals()

        self.assertEqual(result.synced, 1)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0].market_code, "MSFT")

    def test_circuit_open_skips_everything(self):
        self.breaker.can_proceed.return_value = False

        result = fundamentals_sync_svc.sync_fundamentals()

        self.assertTrue(result.circuit_open)
        self.assertEqual(result.synced, 0)
        self.assertEqual(result.skipped, 2)
        self.client.get_all.assert_not_called()

    def test_busy_when_a_sync_is_running(self):
        fundamentals_sync_svc._sync_lock.acquire()
        try:
            result = fundamentals_sync_svc.sync_fundamentals()
        finally:
            fundamentals_sync_svc._sync_lock.release()

        self.assertTrue(result.busy)
        self.client.get_all.assert_not_called()
