import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from db import queries
from routes.currencies import router

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"


def in_memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    return conn


# Shared test app for route tests (no lifespan — no real DB access)
test_app = FastAPI()
test_app.include_router(router, prefix="/api/v1")
client = TestClient(test_app)


# ---------------------------------------------------------------------------
# Query-level tests
# ---------------------------------------------------------------------------


class TestCurrencyQueries(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()

    def tearDown(self):
        self.conn.close()

    def test_get_distinct_codes_empty(self):
        self.assertEqual(queries.get_distinct_codes(self.conn), [])

    def test_get_distinct_codes_after_insert(self):
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "JPY", datetime(2025, 1, 1))
        self.assertEqual(queries.get_distinct_codes(self.conn), ["EUR", "JPY"])

    def test_get_distinct_codes_union(self):
        """Code that appears only as base_code should still be listed."""
        self.conn.execute(
            "INSERT INTO currencies (code, base_code, rate, timestamp) VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        self.assertIn("EUR", queries.get_distinct_codes(self.conn))
        self.assertIn("USD", queries.get_distinct_codes(self.conn))

    def test_code_exists(self):
        self.assertFalse(queries.code_exists(self.conn, "EUR"))
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        self.assertTrue(queries.code_exists(self.conn, "EUR"))

    def test_code_exists_only_as_base(self):
        self.conn.execute(
            "INSERT INTO currencies (code, base_code, rate, timestamp) VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        self.assertTrue(queries.code_exists(self.conn, "EUR"))

    def test_create_self_rate(self):
        ts = datetime(2025, 1, 1, 12, 0, 0)
        queries.create_self_rate(self.conn, "EUR", ts)
        row = self.conn.execute(
            "SELECT * FROM currencies WHERE code = ? AND base_code = ?",
            ("EUR", "EUR"),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["rate"], 1.0)

    def test_get_distinct_pairs_empty(self):
        self.assertEqual(queries.get_distinct_pairs(self.conn), [])

    def test_get_distinct_pairs(self):
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("JPY", "EUR", 160.0, datetime(2025, 1, 1).isoformat()),
        )
        pairs = queries.get_distinct_pairs(self.conn)
        self.assertEqual(len(pairs), 2)
        self.assertIn(("JPY", "EUR"), pairs)
        self.assertIn(("USD", "EUR"), pairs)

    def test_get_distinct_pairs_filtered(self):
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("JPY", "EUR", 160.0, datetime(2025, 1, 1).isoformat()),
        )
        pairs = queries.get_distinct_pairs(self.conn, "USD")
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0], ("USD", "EUR"))

    def test_pair_exists(self):
        self.assertFalse(queries.pair_exists(self.conn, "USD", "EUR"))
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        self.assertTrue(queries.pair_exists(self.conn, "USD", "EUR"))

    def test_insert_rate(self):
        ts = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts)
        row = self.conn.execute(
            "SELECT * FROM currencies WHERE code=? AND base_code=? AND timestamp=?",
            ("USD", "EUR", ts.isoformat()),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["rate"], 1.08)

    def test_get_latest_rate(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.05, ts1.isoformat()),
        )
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, ts2.isoformat()),
        )
        row = queries.get_latest_rate(self.conn, "USD", "EUR")
        assert row is not None
        assert row is not None
        self.assertIsNotNone(row)
        self.assertEqual(row["rate"], 1.08)
        self.assertEqual(row["timestamp"], ts2.isoformat())

    def test_get_latest_rate_nonexistent(self):
        self.assertIsNone(queries.get_latest_rate(self.conn, "USD", "EUR"))

    def test_get_rate_at(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.05, ts1.isoformat()),
        )
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, ts2.isoformat()),
        )
        row = queries.get_rate_at(self.conn, "USD", "EUR", datetime(2025, 3, 1))
        assert row is not None
        self.assertIsNotNone(row)
        self.assertEqual(row["rate"], 1.05)

    def test_get_rate_at_exact(self):
        ts = datetime(2025, 6, 1)
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, ts.isoformat()),
        )
        row = queries.get_rate_at(self.conn, "USD", "EUR", ts)
        assert row is not None
        self.assertIsNotNone(row)
        self.assertEqual(row["rate"], 1.08)

    def test_get_rate_at_never_looks_forward(self):
        # Only a later rate exists: an earlier lookup must NOT see it.
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 6, 2).isoformat()),
        )
        self.assertIsNone(queries.get_rate_at(self.conn, "USD", "EUR", datetime(2025, 6, 1)))

    def test_get_rate_at_weekend_resolves_to_previous_close(self):
        # Fri rate stored; Sat/Sun lookups resolve to Friday (previous-close).
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.05, datetime(2025, 9, 19).isoformat()),
        )
        for day in (20, 21):
            row = queries.get_rate_at(self.conn, "USD", "EUR", datetime(2025, 9, day))
            assert row is not None
            self.assertEqual(row["rate"], 1.05)
            self.assertEqual(row["timestamp"], "2025-09-19T00:00:00")

    def test_get_rate_at_mixed_timestamp_formats(self):
        # Stored values may carry 'Z' suffixes; comparisons must be temporal,
        # not lexicographic ('Z' > '+' would break naive string comparison).
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 0.9, "2025-06-01T00:00:00Z"),
        )
        row = queries.get_rate_at(self.conn, "USD", "EUR", datetime(2025, 6, 1, 12))
        assert row is not None
        self.assertEqual(row["rate"], 0.9)

    def test_get_rate_at_none_before_returns_none(self):
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 6, 1).isoformat()),
        )
        self.assertIsNone(queries.get_rate_at(self.conn, "USD", "EUR", datetime(2025, 1, 1)))

    def test_get_rate_history(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.05, ts1.isoformat()),
        )
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, ts2.isoformat()),
        )
        rows = queries.get_rate_history(self.conn, "USD", "EUR")
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["rate"] for r in rows], [1.05, 1.08])

    def test_get_rate_history_empty(self):
        self.assertEqual(queries.get_rate_history(self.conn, "USD", "EUR"), [])

    def test_update_rate(self):
        ts = datetime(2025, 6, 1)
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, ts.isoformat()),
        )
        ok = queries.update_rate(self.conn, "USD", "EUR", ts, 1.10)
        self.assertTrue(ok)
        row = self.conn.execute(
            "SELECT rate FROM currencies WHERE code=? AND base_code=? AND timestamp=?",
            ("USD", "EUR", ts.isoformat()),
        ).fetchone()
        self.assertEqual(row["rate"], 1.10)

    def test_update_rate_nonexistent(self):
        ok = queries.update_rate(self.conn, "USD", "EUR", datetime(2025, 1, 1), 1.10)
        self.assertFalse(ok)

    def test_delete_pair(self):
        self.conn.execute(
            "INSERT INTO currencies VALUES (?, ?, ?, ?)",
            ("USD", "EUR", 1.08, datetime(2025, 1, 1).isoformat()),
        )
        ok = queries.delete_pair(self.conn, "USD", "EUR")
        self.assertTrue(ok)
        self.assertFalse(queries.pair_exists(self.conn, "USD", "EUR"))

    def test_delete_pair_nonexistent(self):
        ok = queries.delete_pair(self.conn, "USD", "EUR")
        self.assertFalse(ok)

    def test_delete_pair_multiple_rows(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        self.conn.execute("INSERT INTO currencies VALUES (?, ?, ?, ?)", ("USD", "EUR", 1.05, ts1.isoformat()))
        self.conn.execute("INSERT INTO currencies VALUES (?, ?, ?, ?)", ("USD", "EUR", 1.08, ts2.isoformat()))
        queries.delete_pair(self.conn, "USD", "EUR")
        self.assertEqual(len(queries.get_rate_history(self.conn, "USD", "EUR")), 0)


# ---------------------------------------------------------------------------
# Service-level tests
# ---------------------------------------------------------------------------


class TestCurrencyService(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()
        self.patcher = patch("services.currency_svc.get_db", return_value=self.conn)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.conn.close()

    def import_service(self):
        from services import currency_svc

        return currency_svc

    def test_get_codes_empty(self):
        svc = self.import_service()
        self.assertEqual(svc.get_codes(), [])

    def test_get_codes(self):
        svc = self.import_service()
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))
        self.assertEqual(svc.get_codes(), ["EUR", "USD"])

    def test_get_pairs(self):
        svc = self.import_service()
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, datetime(2025, 1, 1))
        pairs = svc.get_pairs()
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].code, "USD")
        self.assertEqual(pairs[0].base_code, "EUR")

    def test_get_pairs_filtered(self):
        svc = self.import_service()
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, datetime(2025, 1, 1))
        queries.insert_rate(self.conn, "JPY", "EUR", 160.0, datetime(2025, 1, 1))
        pairs = svc.get_pairs("USD")
        self.assertEqual(len(pairs), 1)

    def test_get_rate_latest(self):
        svc = self.import_service()
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.05, ts1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts2)
        result = svc.get_rate("USD", "EUR")
        self.assertEqual(result.rate, 1.08)

    def test_get_rate_at_time(self):
        svc = self.import_service()
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.05, ts1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts2)
        result = svc.get_rate("USD", "EUR", at=datetime(2025, 3, 1))
        self.assertEqual(result.rate, 1.05)

    def test_get_rate_auto_invert(self):
        svc = self.import_service()
        ts = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts)
        result = svc.get_rate("EUR", "USD")
        self.assertAlmostEqual(result.rate, 1.0 / 1.08)
        self.assertTrue(result.inverted)

    def test_get_rate_not_found(self):
        svc = self.import_service()
        with self.assertRaises(svc.PairNotFound):
            svc.get_rate("EUR", "USD")

    def test_get_history(self):
        svc = self.import_service()
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.05, ts1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts2)
        history = svc.get_history("USD", "EUR")
        self.assertEqual(len(history), 2)
        self.assertEqual([h.rate for h in history], [1.05, 1.08])

    def test_get_history_auto_invert(self):
        svc = self.import_service()
        ts = datetime(2025, 1, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts)
        history = svc.get_history("EUR", "USD")
        self.assertEqual(len(history), 1)
        self.assertAlmostEqual(history[0].rate, 1.0 / 1.08)
        self.assertTrue(history[0].inverted)

    def test_get_history_not_found(self):
        svc = self.import_service()
        with self.assertRaises(svc.PairNotFound):
            svc.get_history("EUR", "USD")


class TestBusinessDayStaleness(unittest.TestCase):
    """business_days_between / is_stale_rate semantics (§16.4)."""

    def setUp(self):
        from services import currency_svc

        self.svc = currency_svc

    def test_same_day_and_backward_are_zero(self):
        d = datetime(2025, 9, 17).date()  # Wednesday
        self.assertEqual(self.svc.business_days_between(d, d), 0)
        self.assertEqual(self.svc.business_days_between(datetime(2025, 9, 18).date(), d), 0)

    def test_friday_to_sunday_is_zero_business_days(self):
        self.assertEqual(
            self.svc.business_days_between(datetime(2025, 9, 19).date(), datetime(2025, 9, 21).date()),
            0,
        )

    def test_friday_to_monday_is_one(self):
        self.assertEqual(
            self.svc.business_days_between(datetime(2025, 9, 19).date(), datetime(2025, 9, 22).date()),
            1,
        )

    def test_friday_to_tuesday_is_two(self):
        self.assertEqual(
            self.svc.business_days_between(datetime(2025, 9, 19).date(), datetime(2025, 9, 23).date()),
            2,
        )

    def test_weekdays_in_between_counted(self):
        # Wed 10th → Thu 18th spans Thu,Fri,Mon,Tue,Wed,Thu = 6.
        self.assertEqual(
            self.svc.business_days_between(datetime(2025, 9, 10).date(), datetime(2025, 9, 18).date()),
            6,
        )

    def test_is_stale_threshold(self):
        friday = datetime(2025, 9, 19).date()
        sunday = datetime(2025, 9, 21).date()
        monday = datetime(2025, 9, 22).date()
        tuesday = datetime(2025, 9, 23).date()
        self.assertFalse(self.svc.is_stale_rate(friday, sunday))
        self.assertFalse(self.svc.is_stale_rate(friday, monday))
        self.assertTrue(self.svc.is_stale_rate(friday, tuesday))


# ---------------------------------------------------------------------------
# Route-level tests
# ---------------------------------------------------------------------------


class TestCurrencyRoutes(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()
        self.patcher = patch("services.currency_svc.get_db", return_value=self.conn)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.conn.close()

    # GET /currencies -------------------------------------------------------
    def test_list_codes_empty(self):
        resp = client.get("/api/v1/currencies")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [])

    def test_list_codes(self):
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        resp = client.get("/api/v1/currencies")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("EUR", resp.json())

    # GET /currencies/rates -------------------------------------------------
    def test_list_pairs_empty(self):
        resp = client.get("/api/v1/currencies/rates")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [])

    def test_list_pairs(self):
        now = datetime.now(UTC)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, now)
        resp = client.get("/api/v1/currencies/rates")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 1)
        self.assertEqual(resp.json()[0], {"code": "USD", "base_code": "EUR"})

    def test_list_pairs_filtered(self):
        now = datetime.now(UTC)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, now)
        queries.insert_rate(self.conn, "JPY", "EUR", 160.0, now)
        resp = client.get("/api/v1/currencies/rates?code=JPY")
        self.assertEqual(len(resp.json()), 1)

    # GET /currencies/rates/{code}/{base_code} ------------------------------
    def test_get_latest_rate(self):
        now = datetime.now(UTC)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, now)
        resp = client.get("/api/v1/currencies/rates/USD/EUR")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["rate"], 1.08)

    def test_get_rate_at_time(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.05, ts1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts2)
        resp = client.get("/api/v1/currencies/rates/USD/EUR?at=2025-03-01T00:00:00")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["rate"], 1.05)

    def test_get_rate_auto_inverted(self):
        now = datetime.now(UTC)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, now)
        resp = client.get("/api/v1/currencies/rates/EUR/USD")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertAlmostEqual(data["rate"], 1.0 / 1.08)
        self.assertTrue(data["inverted"])

    def test_get_rate_not_found(self):
        resp = client.get("/api/v1/currencies/rates/EUR/USD")
        self.assertEqual(resp.status_code, 404)

    # GET /currencies/rates/{code}/{base_code}/history ----------------------
    def test_get_rate_history(self):
        ts1 = datetime(2025, 1, 1)
        ts2 = datetime(2025, 6, 1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.05, ts1)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, ts2)
        resp = client.get("/api/v1/currencies/rates/USD/EUR/history")
        self.assertEqual(resp.status_code, 200)
        rates = [r["rate"] for r in resp.json()]
        self.assertEqual(rates, [1.05, 1.08])

    def test_get_rate_history_auto_inverted(self):
        now = datetime.now(UTC)
        queries.insert_rate(self.conn, "USD", "EUR", 1.08, now)
        resp = client.get("/api/v1/currencies/rates/EUR/USD/history")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 1)
        self.assertAlmostEqual(data[0]["rate"], 1.0 / 1.08)
        self.assertTrue(data[0]["inverted"])

    def test_get_rate_history_not_found(self):
        resp = client.get("/api/v1/currencies/rates/EUR/USD/history")
        self.assertEqual(resp.status_code, 404)


# ---------------------------------------------------------------------------
# Sync tests
# ---------------------------------------------------------------------------


class TestSync(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()
        self.db_patcher = patch("services.currency_svc.get_db", return_value=self.conn)
        self.db_patcher.start()

        self.client_patcher = patch("services.currency_svc.get_market_client")
        self.mock_get_client = self.client_patcher.start()

    def tearDown(self):
        self.client_patcher.stop()
        self.db_patcher.stop()
        self.conn.close()

    def import_service(self):
        from services import currency_svc

        return currency_svc

    # _get_fx_pairs ---------------------------------------------------------

    def test_get_fx_pairs_three_codes(self):
        svc = self.import_service()
        pairs = svc._get_fx_pairs(["EUR", "JPY", "USD"])
        self.assertEqual(len(pairs), 3)
        self.assertIn(("EUR", "JPY", "EURJPY=X"), pairs)
        self.assertIn(("EUR", "USD", "EURUSD=X"), pairs)
        self.assertIn(("JPY", "USD", "JPYUSD=X"), pairs)

    def test_get_fx_pairs_two_codes(self):
        svc = self.import_service()
        pairs = svc._get_fx_pairs(["USD", "EUR"])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0], ("USD", "EUR", "USDEUR=X"))

    def test_get_fx_pairs_one_code(self):
        svc = self.import_service()
        self.assertEqual(svc._get_fx_pairs(["USD"]), [])

    # sync_rates ------------------------------------------------------------

    def test_sync_rates_happy_path(self):
        from db import queries

        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.return_value = {
            "symbol": "EURUSD=X",
            "history": {
                "2025-06-01 00:00:00+00:00": {"Open": 1.05, "High": 1.06, "Low": 1.04, "Close": 1.055, "Volume": 0},
                "2025-06-02 00:00:00+00:00": {"Open": 1.06, "High": 1.07, "Low": 1.05, "Close": 1.065, "Volume": 0},
            },
        }
        self.mock_get_client.return_value = mock_client

        svc = self.import_service()
        result = svc.sync_rates()

        self.assertTrue(result["synced"])
        self.assertEqual(result["total_rates"], 2)
        self.assertEqual(len(result["pairs"]), 1)
        self.assertEqual(result["pairs"][0]["rates_added"], 2)

        rows = queries.get_rate_history(self.conn, "EUR", "USD")
        self.assertEqual(len(rows), 2)

    def test_sync_rates_three_codes(self):
        from db import queries

        for code in ("EUR", "JPY", "USD"):
            queries.create_self_rate(self.conn, code, datetime(2025, 1, 1))

        def mock_get_all(symbol):
            base = symbol.replace("=X", "")
            data = {
                "symbol": symbol,
                "history": {
                    "2025-06-01 00:00:00+00:00": {"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.1, "Volume": 0},
                },
            }
            if "JPY" in base:
                data["history"]["2025-06-01 00:00:00+00:00"]["Close"] = 110.0
            return data

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.side_effect = mock_get_all
        self.mock_get_client.return_value = mock_client

        svc = self.import_service()
        result = svc.sync_rates()

        self.assertTrue(result["synced"])
        self.assertEqual(result["total_rates"], 3)
        self.assertEqual(len(result["pairs"]), 3)
        for p in result["pairs"]:
            self.assertEqual(p["rates_added"], 1)

    def test_sync_rates_no_codes(self):
        svc = self.import_service()
        with self.assertRaises(svc.CurrencyError):
            svc.sync_rates()

    # deep backfill windows --------------------------------------------------

    def test_sync_windows_chunks_over_one_year(self):
        svc = self.import_service()
        windows = svc._sync_windows(datetime(2024, 1, 1), datetime(2025, 6, 1))
        self.assertEqual(windows[0], (datetime(2024, 1, 1), datetime(2024, 12, 31)))
        self.assertEqual(windows[1], (datetime(2025, 1, 1), datetime(2025, 6, 1)))
        for w_start, w_end in windows:
            self.assertLessEqual((w_end - w_start).days, 365)

    def test_sync_windows_short_range_single_window(self):
        svc = self.import_service()
        windows = svc._sync_windows(datetime(2025, 2, 12), datetime(2025, 3, 1))
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0], (datetime(2025, 2, 12), datetime(2025, 3, 1)))

    def test_sync_rates_deep_backfill_windows(self):
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        captured = []

        def fake_get_all(symbol, start=None, end=None):
            captured.append((symbol, start, end))
            return {
                "symbol": symbol,
                "history": {
                    "2025-06-01 00:00:00+00:00": {"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.1, "Volume": 0},
                },
            }

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.side_effect = fake_get_all
        self.mock_get_client.return_value = mock_client

        svc = self.import_service()
        with patch.object(queries, "get_earliest_transaction_timestamp", return_value="2024-06-01T12:00:00"):
            result = svc.sync_rates(pace_seconds=0)

        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        expected_start = (datetime(2024, 6, 1) - timedelta(days=7)).strftime("%Y-%m-%d")

        self.assertTrue(captured)
        symbols = {c[0] for c in captured}
        self.assertEqual(symbols, {"EURUSD=X"})
        self.assertEqual(captured[0][1], expected_start)
        self.assertEqual(captured[-1][2], today.strftime("%Y-%m-%d"))

        for _, s, e in captured:
            span = (datetime.fromisoformat(e) - datetime.fromisoformat(s)).days
            self.assertLessEqual(span, 365)
        for (_, _, e1), (_, s2, _) in zip(captured, captured[1:], strict=False):
            self.assertEqual(datetime.fromisoformat(e1) + timedelta(days=1), datetime.fromisoformat(s2))

        pair = result["pairs"][0]
        self.assertEqual(pair["windows"], len(captured))
        self.assertEqual(pair["start"], expected_start)
        self.assertGreaterEqual(result["total_rates"], len(captured))

    def test_sync_rates_without_transactions_uses_default_window(self):
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.return_value = {
            "symbol": "EURUSD=X",
            "history": {
                "2025-06-01 00:00:00+00:00": {"Open": 1.05, "Close": 1.055},
            },
        }
        self.mock_get_client.return_value = mock_client

        svc = self.import_service()
        result = svc.sync_rates(pace_seconds=0)

        for call_args in mock_client.get_all.call_args_list:
            self.assertIsNone(call_args.kwargs.get("start"))
            self.assertIsNone(call_args.kwargs.get("end"))
        self.assertNotIn("windows", result["pairs"][0])
        self.assertNotIn("start", result["pairs"][0])

    def test_sync_rates_market_api_error(self):
        from db import queries

        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.side_effect = RuntimeError("API down")
        self.mock_get_client.return_value = mock_client

        svc = self.import_service()
        result = svc.sync_rates()

        self.assertTrue(result["synced"])
        self.assertIn("warning", result)
        self.assertEqual(result["pairs"][0]["rates_added"], 0)

    # POST /sync route ------------------------------------------------------

    def test_sync_route(self):
        from db import queries

        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        mock_client = unittest.mock.MagicMock()
        mock_client.get_all.return_value = {
            "symbol": "EURUSD=X",
            "history": {
                "2025-06-01 00:00:00+00:00": {"Open": 1.05, "High": 1.06, "Low": 1.04, "Close": 1.055, "Volume": 0},
            },
        }
        self.mock_get_client.return_value = mock_client

        resp = client.post("/api/v1/currencies/sync")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["synced"])
        self.assertEqual(data["total_rates"], 1)

    def test_sync_route_no_codes(self):
        resp = client.post("/api/v1/currencies/sync")
        self.assertEqual(resp.status_code, 503)


# ---------------------------------------------------------------------------
# Holdings & Rate Chart tests
# ---------------------------------------------------------------------------


class TestHoldingsAndRateChart(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()
        self.db_patcher = patch("services.currency_svc.get_db", return_value=self.conn)
        self.db_patcher.start()

    def tearDown(self):
        self.db_patcher.stop()
        self.conn.close()

    def import_service(self):
        from services import currency_svc

        return currency_svc

    def test_get_cash_by_currency_as_of_empty(self):
        from db.analytics_queries import get_cash_by_currency_as_of

        result = get_cash_by_currency_as_of(self.conn, "2025-06-01")
        self.assertEqual(result, {})

    def test_get_cash_by_currency_as_of(self):
        from db.analytics_queries import get_cash_by_currency_as_of

        self.conn.execute("INSERT INTO entities (id, name, entity_type, country) VALUES (1, 'Bank', 'BANK', 'US')")
        self.conn.execute(
            "INSERT INTO transactions (id, entity_id, type, currency, total_value, timestamp) VALUES (1, 1, 'INCOME', 'USD', 1000, '2025-05-01')"
        )
        self.conn.execute(
            "INSERT INTO transactions (id, entity_id, type, currency, total_value, timestamp) VALUES (2, 1, 'INCOME', 'EUR', 500, '2025-05-15')"
        )
        self.conn.execute(
            "INSERT INTO transactions (id, entity_id, type, currency, total_value, timestamp) VALUES (3, 1, 'MONEY_OUT', 'USD', 200, '2025-06-01')"
        )
        result = get_cash_by_currency_as_of(self.conn, "2025-06-01")
        assert result is not None
        self.assertAlmostEqual(result["USD"], 800)
        self.assertAlmostEqual(result["EUR"], 500)

    def test_get_investment_by_currency_as_of_empty(self):
        from db.analytics_queries import get_investment_by_currency_as_of

        result = get_investment_by_currency_as_of(self.conn, "2025-06-01")
        self.assertEqual(result, {})

    def test_get_historical_holdings_empty(self):
        svc = self.import_service()
        result = svc.get_historical_holdings("2025-06-01", "2025-06-03", "USD")
        self.assertEqual(result.dates, ["2025-06-01", "2025-06-02", "2025-06-03"])
        self.assertEqual(result.series, [])
        self.assertEqual(result.latest_raw, {})

    def test_get_historical_holdings_with_cash(self):
        svc = self.import_service()
        from db import queries

        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.insert_rate(self.conn, "EUR", "USD", 1.1, datetime(2025, 6, 1))

        self.conn.execute("INSERT INTO entities (id, name, entity_type, country) VALUES (1, 'Bank', 'BANK', 'US')")
        self.conn.execute(
            "INSERT INTO transactions (id, entity_id, type, currency, total_value, timestamp) VALUES (1, 1, 'INCOME', 'USD', 1000, '2025-05-01')"
        )
        self.conn.execute(
            "INSERT INTO transactions (id, entity_id, type, currency, total_value, timestamp) VALUES (2, 1, 'INCOME', 'EUR', 500, '2025-05-15')"
        )

        result = svc.get_historical_holdings("2025-06-01", "2025-06-01", "USD")
        self.assertEqual(len(result.dates), 1)
        self.assertEqual(len(result.series), 2)

        usd_series = next(s for s in result.series if s.currency == "USD")
        eur_series = next(s for s in result.series if s.currency == "EUR")
        self.assertAlmostEqual(usd_series.values[0], 1000)
        self.assertAlmostEqual(eur_series.values[0], 550)

        self.assertAlmostEqual(result.latest_raw["USD"], 1000)
        self.assertAlmostEqual(result.latest_raw["EUR"], 500)

    def test_get_rate_chart_data_empty(self):
        svc = self.import_service()
        result = svc.get_rate_chart_data("USD")
        self.assertEqual(result.labels, [])
        self.assertEqual(result.datasets, [])

    def test_get_rate_chart_data_with_data(self):
        svc = self.import_service()
        from db import queries

        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))
        queries.insert_rate(self.conn, "EUR", "USD", 1.1, datetime(2025, 6, 1))
        queries.insert_rate(self.conn, "EUR", "USD", 1.12, datetime(2025, 6, 2))

        result = svc.get_rate_chart_data("USD", "2025-06-01", "2025-06-02")
        self.assertEqual(result.labels, ["2025-06-01", "2025-06-02"])
        self.assertEqual(len(result.datasets), 1)
        self.assertEqual(result.datasets[0].label, "EUR/USD")
        self.assertEqual(result.datasets[0].axis, "left")
        self.assertAlmostEqual(result.datasets[0].data[0], 1.1)

    def test_get_rate_chart_data_jpy_inversion(self):
        svc = self.import_service()
        from db import queries

        queries.create_self_rate(self.conn, "JPY", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))
        queries.insert_rate(self.conn, "JPY", "USD", 0.00625, datetime(2025, 6, 1))

        result = svc.get_rate_chart_data("USD", "2025-06-01", "2025-06-01")
        self.assertEqual(len(result.datasets), 1)
        self.assertEqual(result.datasets[0].label, "JPY/USD")
        self.assertEqual(result.datasets[0].axis, "right")
        self.assertAlmostEqual(result.datasets[0].data[0], 160.0)

    def test_get_rate_chart_data_aligns_dates_across_pairs(self):
        svc = self.import_service()
        from db import queries

        queries.create_self_rate(self.conn, "EUR", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "JPY", datetime(2025, 1, 1))
        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))
        # EUR/USD misses the first date; EUR/JPY misses the third date.
        queries.insert_rate(self.conn, "EUR", "USD", 1.10, datetime(2025, 6, 2))
        queries.insert_rate(self.conn, "EUR", "USD", 1.12, datetime(2025, 6, 3))
        queries.insert_rate(self.conn, "EUR", "USD", 1.13, datetime(2025, 6, 4))
        queries.insert_rate(self.conn, "EUR", "JPY", 170.0, datetime(2025, 6, 1))
        queries.insert_rate(self.conn, "EUR", "JPY", 172.0, datetime(2025, 6, 2))
        queries.insert_rate(self.conn, "EUR", "JPY", 174.0, datetime(2025, 6, 4))

        result = svc.get_rate_chart_data("EUR", "2025-06-01", "2025-06-04")
        self.assertEqual(result.labels, ["2025-06-01", "2025-06-02", "2025-06-03", "2025-06-04"])
        by_label = {d.label: d for d in result.datasets}
        self.assertEqual(set(by_label), {"JPY/EUR", "USD/EUR"})

        usd = by_label["USD/EUR"].data
        self.assertEqual(len(usd), 4)
        self.assertIsNone(usd[0])
        self.assertAlmostEqual(usd[1], 1 / 1.10)
        self.assertAlmostEqual(usd[2], 1 / 1.12)
        self.assertAlmostEqual(usd[3], 1 / 1.13)

        jpy = by_label["JPY/EUR"].data
        self.assertEqual(len(jpy), 4)
        self.assertAlmostEqual(jpy[0], 170.0)
        self.assertAlmostEqual(jpy[1], 172.0)
        self.assertAlmostEqual(jpy[2], 172.0)  # forward-filled holiday
        self.assertAlmostEqual(jpy[3], 174.0)

    # Route tests -----------------------------------------------------------

    def test_holdings_route(self):
        from db import queries

        queries.create_self_rate(self.conn, "USD", datetime(2025, 1, 1))

        resp = client.get("/api/v1/currencies/holdings?start_date=2025-06-01&end_date=2025-06-01")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["dates"], ["2025-06-01"])

    def test_rate_chart_route(self):
        resp = client.get("/api/v1/currencies/rate-chart?base_currency=USD")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("labels", data)
        self.assertIn("datasets", data)


if __name__ == "__main__":
    unittest.main()
