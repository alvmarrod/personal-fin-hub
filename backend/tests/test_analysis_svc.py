import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from db.connection import ProfileScopedConnection
from services import analysis_svc

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"

YEARS = ["2021-09-30", "2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]


def _info() -> dict:
    return {
        "trailingEps": 5,
        "earningsGrowth": 0.10,
        "returnOnEquity": 0.20,
        "debtToEquity": 30,
        "profitMargins": 0.12,
        "operatingMargins": 0.18,
        "pegRatio": 2.4,
        "overallRisk": 4,
        "freeCashflow": 18,
        "revenueGrowth": 0.08,
        "forwardPE": 18,
        "trailingPE": 24,
        "priceToBook": 4.8,
        "marketCap": 30_000_000_000,
        "targetMeanPrice": 135,
        "fiftyTwoWeekLow": 100,
        "fiftyTwoWeekHigh": 130,
        "beta": 1.1,
        "recommendationKey": "buy",
        "currentPrice": 120,
        "longName": "Test Inc.",
        "sector": "Technology",
        "industry": "Software",
    }


def _financials(years=YEARS, revenue=None, net_income=None) -> dict:
    revenue = revenue or [100, 112, 126, 139, 154]
    net_income = net_income or [12, 14, 15, 18, 21]
    return {
        "Total Revenue": dict(zip(years, revenue, strict=False)),
        "Net Income": dict(zip(years, net_income, strict=False)),
        "Operating Income": {years[-1]: 40},
        "Tax Provision": {years[-1]: 10},
        "Pretax Income": {years[-1]: 40},
    }


def _payload() -> dict:
    return {
        "info": _info(),
        "financials": _financials(),
        "balance_sheet": {
            "Total Stockholder Equity": dict(zip(YEARS, [66.67, 73.68, 81.08, 90, 100], strict=False)),
            "Total Debt": {YEARS[-1]: 30},
            "Cash And Cash Equivalents": {YEARS[-1]: 20},
            "Invested Capital": {YEARS[-1]: 200},
        },
        "cashflow": {"Free Cash Flow": dict(zip(YEARS, [9, 11, 12, 15, 18], strict=False))},
        "dividends": {YEARS[-1]: 1.2},
    }


def in_memory_db() -> ProfileScopedConnection:
    conn: ProfileScopedConnection = sqlite3.connect(
        ":memory:", factory=ProfileScopedConnection, check_same_thread=False
    )
    conn.profile_id = 1
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute("INSERT INTO profiles (id, name) VALUES (1, 'Default')")
    conn.execute(
        "INSERT INTO market_assets (market_code, asset_type, currency_code, name) VALUES ('AAPL', 'STOCK', 'USD', 'Apple Inc.')"
    )
    conn.execute(
        "INSERT INTO market_assets (market_code, asset_type, currency_code, name) VALUES ('VOO', 'ETF', 'USD', 'Vanguard S&P 500')"
    )
    conn.execute(
        "INSERT INTO prices (market_code, timestamp, price, provider) VALUES ('AAPL', '2026-12-01', 120, 'market-api')"
    )
    conn.execute(
        "INSERT INTO prices (market_code, timestamp, price, provider) VALUES ('VOO', '2026-12-01', 400, 'market-api')"
    )
    conn.execute(
        "INSERT INTO market_fundamentals (market_code, fetched_at, provider, payload) VALUES (?, ?, ?, ?)",
        ("AAPL", "2026-12-01T12:00:00+00:00", "market-api", json.dumps(_payload())),
    )
    conn.commit()
    return conn


class TestScreenerAnalysis(unittest.TestCase):
    def test_fair_value_checklist_and_trends(self):
        analysis = analysis_svc.analyse(_payload(), 120.0)

        self.assertAlmostEqual(analysis["fair_value"], 192.66, places=2)
        self.assertAlmostEqual(analysis["margin_of_safety_pct"], 37.72, places=2)
        self.assertEqual(analysis["checklist_score"], 8)
        self.assertEqual(analysis["checklist_max"], 8)
        self.assertEqual(analysis["checklist_verdict"], "strong")
        self.assertEqual(analysis["trends"].overall, "growing")
        self.assertEqual(analysis["fair_value_growth_source"], "5y_net_income_cagr")
        self.assertEqual(analysis["fair_value_eps_source"], "trailing_eps")
        self.assertEqual(analysis["fair_value_warnings"], [])

        fundamentals = analysis["fundamentals"]
        self.assertAlmostEqual(fundamentals.roe_pct, 21.0, places=2)
        self.assertAlmostEqual(fundamentals.roic_pct, 15.0, places=2)
        self.assertAlmostEqual(fundamentals.debt_to_equity_pct, 30.0, places=2)
        self.assertAlmostEqual(fundamentals.dividend_yield_pct, 1.0, places=2)
        self.assertAlmostEqual(fundamentals.target_upside_pct, 12.5, places=2)
        self.assertAlmostEqual(fundamentals.operating_margin_pct, 18.0, places=2)
        self.assertAlmostEqual(fundamentals.peg, 2.4, places=2)
        self.assertEqual(fundamentals.overall_risk, 4)
        self.assertAlmostEqual(fundamentals.fcf_margin_pct, 11.69, places=2)

        criteria = {criterion.key: criterion for criterion in analysis["criteria"]}
        self.assertTrue(criteria["roe"].passed)
        self.assertTrue(criteria["roic"].passed)
        self.assertTrue(criteria["margin_of_safety"].passed)

        revenue = analysis["trends"].metrics["revenue"]
        self.assertAlmostEqual(revenue.change_pct, 11.4, places=1)
        self.assertEqual(revenue.verdict, "growing")
        roe = analysis["trends"].metrics["roe"]
        self.assertAlmostEqual(roe.change_pp, 3.0, places=1)
        self.assertEqual(roe.verdict, "improving")

    def test_fair_value_unavailable_without_positive_eps_or_growth(self):
        payload = _payload()
        payload["info"]["trailingEps"] = 0
        payload["info"]["trailingPE"] = None
        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertIsNone(analysis["fair_value"])
        self.assertIsNone(analysis["margin_of_safety_pct"])
        criteria = {criterion.key: criterion for criterion in analysis["criteria"]}
        self.assertFalse(criteria["margin_of_safety"].available)

    def test_fair_value_explains_non_positive_growth(self):
        years = ["2021-09-30", "2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(
            years=years,
            revenue=[240, 230, 220, 210, 200],
            net_income=[100, 95, 90, 85, 80],
        )
        payload["info"]["earningsGrowth"] = None

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertIsNone(analysis["fair_value"])
        self.assertIsNone(analysis["margin_of_safety_pct"])
        self.assertIn("growth_non_positive", analysis["fair_value_warnings"])
        self.assertNotIn("growth_unavailable", analysis["fair_value_warnings"])
        self.assertEqual(analysis["fair_value_growth_source"], "5y_net_income_cagr")
        self.assertAlmostEqual(analysis["fair_value_growth_raw"], -0.0543, places=3)
        criteria = {criterion.key: criterion for criterion in analysis["criteria"]}
        self.assertFalse(criteria["margin_of_safety"].available)

    def test_fair_value_reports_unavailable_when_growth_has_no_data(self):
        payload = _payload()
        payload["financials"] = _financials(
            years=["2025-09-30"],
            revenue=[100],
            net_income=[12],
        )
        payload["info"]["earningsGrowth"] = None

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertIsNone(analysis["fair_value"])
        self.assertIn("growth_unavailable", analysis["fair_value_warnings"])
        self.assertNotIn("growth_non_positive", analysis["fair_value_warnings"])
        self.assertIsNone(analysis["fair_value_growth_raw"])
        self.assertIsNone(analysis["fair_value_growth_source"])

    def test_negative_peg_is_unavailable(self):
        payload = _payload()
        payload["info"]["pegRatio"] = -1.5
        payload["info"]["earningsGrowth"] = -0.1

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertIsNone(analysis["fundamentals"].peg)

    def test_fair_value_has_no_growth_cap(self):
        years = ["2021-09-30", "2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(
            years=years,
            revenue=[100, 120, 150, 190, 240],
            net_income=[10, 20, 40, 80, 160],
        )
        payload["balance_sheet"]["Total Stockholder Equity"] = dict.fromkeys(years, 100)
        payload["cashflow"]["Free Cash Flow"] = dict(zip(years, [5, 10, 20, 40, 80], strict=False))

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertAlmostEqual(analysis["fair_value"], 1042.5, places=2)
        self.assertIn("fair_value_outlier", analysis["fair_value_warnings"])
        self.assertNotIn("growth_capped", analysis["fair_value_warnings"])
        criteria = {criterion.key: criterion for criterion in analysis["criteria"]}
        self.assertFalse(criteria["margin_of_safety"].available)

    def test_growth_percentage_is_normalized(self):
        years = ["2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(
            years=years,
            revenue=[100, 110],
            net_income=[10, 11],
        )
        payload["balance_sheet"]["Total Stockholder Equity"] = {
            years[-1]: 100,
        }
        payload["cashflow"]["Free Cash Flow"] = dict(zip(years, [5, 6], strict=False))
        payload["info"]["earningsGrowth"] = 15

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertAlmostEqual(analysis["fair_value"], 192.5, places=2)
        self.assertIn("growth_normalized", analysis["fair_value_warnings"])
        self.assertNotIn("growth_capped", analysis["fair_value_warnings"])
        self.assertEqual(analysis["fair_value_growth_source"], "earnings_growth")

    def test_eps_pe_mismatch_uses_the_pe_implied_eps(self):
        payload = _payload()
        payload["info"]["trailingEps"] = 40
        payload["info"]["trailingPE"] = 25

        analysis = analysis_svc.analyse(payload, 120.0)

        self.assertAlmostEqual(analysis["fair_value_eps"], 4.8, places=2)
        self.assertEqual(analysis["fair_value_eps_source"], "pe_implied")
        self.assertIn("eps_pe_mismatch", analysis["fair_value_warnings"])

    def test_declining_business_trend(self):
        years = ["2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(
            years=years,
            revenue=[100, 90, 80, 70],
            net_income=[10, 8, 6, 4],
        )
        payload["financials"]["Operating Income"] = {years[-1]: 10}
        payload["financials"]["Tax Provision"] = {years[-1]: 2}
        payload["financials"]["Pretax Income"] = {years[-1]: 10}
        payload["balance_sheet"]["Total Stockholder Equity"] = dict(zip(years, [50, 60, 80, 100], strict=False))
        payload["cashflow"]["Free Cash Flow"] = dict(zip(years, [5, 4, 3, 2], strict=False))
        payload["info"]["earningsGrowth"] = 0.05
        payload["info"]["revenueGrowth"] = -0.10

        analysis = analysis_svc.analyse(payload, 60.0)
        metrics = analysis["trends"].metrics

        self.assertEqual(metrics["revenue"].verdict, "declining")
        self.assertEqual(metrics["net_income"].verdict, "declining")
        self.assertEqual(metrics["free_cashflow"].verdict, "declining")
        self.assertEqual(metrics["net_margin"].verdict, "deteriorating")
        self.assertEqual(analysis["trends"].overall, "deteriorating")

    def test_volatile_trend(self):
        years = ["2021-09-30", "2022-09-30", "2023-09-30", "2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(
            years=years,
            revenue=[100, 120, 95, 130, 90],
            net_income=[10, 12, 9, 13, 8],
        )
        payload["cashflow"]["Free Cash Flow"] = dict(zip(years, [5, 7, 4, 8, 3], strict=False))

        analysis = analysis_svc.analyse(payload, 100.0)

        self.assertEqual(analysis["trends"].metrics["revenue"].verdict, "volatile")
        self.assertEqual(analysis["trends"].overall, "mixed")

    def test_insufficient_trend(self):
        years = ["2024-09-30", "2025-09-30"]
        payload = _payload()
        payload["financials"] = _financials(years=years, revenue=[100, 110], net_income=[10, 11])
        payload["balance_sheet"]["Total Stockholder Equity"] = {years[-1]: 100}
        payload["cashflow"]["Free Cash Flow"] = dict(zip(years, [5, 6], strict=False))

        analysis = analysis_svc.analyse(payload, 100.0)

        self.assertEqual(analysis["trends"].metrics["revenue"].verdict, "insufficient")
        self.assertEqual(analysis["trends"].overall, "insufficient")


class TestScreenerReads(unittest.TestCase):
    def setUp(self):
        self.db = in_memory_db()
        self.db_patcher = patch("services.analysis_svc.get_db", return_value=self.db)
        self.db_patcher.start()
        self.addCleanup(self.db_patcher.stop)
        self.held_patcher = patch("services.analysis_svc._held_codes", return_value={"AAPL"})
        self.held_patcher.start()
        self.addCleanup(self.held_patcher.stop)

    def tearDown(self):
        self.db.close()

    def test_list_analysis(self):
        result = analysis_svc.list_analysis()

        self.assertEqual(result.counts.total, 1)
        self.assertEqual(result.counts.stocks, 1)
        self.assertEqual(result.counts.analysed, 1)
        self.assertIsNotNone(result.as_of)

        items = {item.market_code: item for item in result.items}
        self.assertNotIn("VOO", items)
        self.assertTrue(items["AAPL"].held)
        self.assertTrue(items["AAPL"].has_fundamentals)
        assert items["AAPL"].price is not None
        assert items["AAPL"].fair_value is not None
        self.assertAlmostEqual(items["AAPL"].price, 120.0)
        self.assertAlmostEqual(items["AAPL"].fair_value, 192.66, places=2)
        self.assertEqual(items["AAPL"].checklist_score, 8)
        self.assertEqual(items["AAPL"].checklist_verdict, "strong")
        self.assertFalse(items["AAPL"].fair_value_flagged)
        self.assertEqual(items["AAPL"].trend, "growing")

    def test_detail(self):
        detail = analysis_svc.get_analysis("AAPL")

        self.assertEqual(detail.long_name, "Test Inc.")
        self.assertEqual(detail.sector, "Technology")
        assert detail.fair_value_eps is not None
        assert detail.fair_value_growth_pct is not None
        assert detail.trends is not None
        self.assertAlmostEqual(detail.fair_value_eps, 5.0)
        self.assertAlmostEqual(detail.fair_value_growth_pct, 15.016, places=2)
        self.assertEqual(detail.fair_value_eps_source, "trailing_eps")
        self.assertEqual(detail.fair_value_growth_source, "5y_net_income_cagr")
        self.assertEqual(detail.fair_value_warnings, [])
        self.assertIsNotNone(detail.fundamentals)
        self.assertEqual(detail.trends.years, YEARS)
        self.assertEqual(detail.trends.overall, "growing")
        self.assertEqual(len(detail.criteria), 8)

    def test_detail_for_asset_without_fundamentals(self):
        detail = analysis_svc.get_analysis("VOO")

        self.assertFalse(detail.has_fundamentals)
        self.assertEqual(detail.criteria, [])
        self.assertIsNone(detail.trends)

    def test_unknown_market_asset(self):
        with self.assertRaises(analysis_svc.AnalysisNotFound):
            analysis_svc.get_analysis("NOPE")
