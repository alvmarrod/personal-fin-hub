import sqlite3
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from db.connection import ProfileScopedConnection

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"


def in_memory_db() -> ProfileScopedConnection:
    conn: ProfileScopedConnection = sqlite3.connect(
        ":memory:", factory=ProfileScopedConnection, check_same_thread=False
    )
    conn.profile_id = 1
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute("INSERT INTO profiles (id, name) VALUES (1, 'Default')")
    conn.commit()
    return conn


class TestRetirementSimulation(unittest.TestCase):
    def setUp(self):
        from services import retirement_svc

        self.svc = retirement_svc

    def _body(self, **overrides):
        from models import RetirementSimulation

        values: dict[str, Any] = {
            "mode": "save_to_income",
            "current_age": 35,
            "retirement_age": 67,
            "life_expectancy": 90,
            "current_savings": 50000.0,
            "target_monthly_income": 2500.0,
            "annual_return": 5.0,
        }
        values.update(overrides)
        return RetirementSimulation(**values)

    def test_income_from_capital(self):
        result = self.svc.simulate(
            self._body(
                mode="income_from_capital",
                current_age=None,
                life_expectancy=90,
                current_savings=None,
                target_monthly_income=None,
                capital_at_retirement=500000.0,
                annual_return=4.0,
            )
        )
        self.assertAlmostEqual(result.monthly_income, 2754.40, places=2)
        self.assertAlmostEqual(result.capital_at_retirement, 500000.0, places=2)
        self.assertEqual(len(result.schedule), 277)
        self.assertAlmostEqual(result.schedule[-1].balance, 0.0, places=2)

    def test_capital_for_income(self):
        result = self.svc.simulate(
            self._body(
                mode="capital_for_income",
                current_age=None,
                current_savings=None,
                capital_at_retirement=None,
                annual_return=4.0,
            )
        )
        self.assertAlmostEqual(result.capital_at_retirement, 453818.65, places=2)
        self.assertAlmostEqual(result.monthly_income, 2500.0, places=2)
        self.assertEqual(len(result.schedule), 277)

    def test_save_to_capital(self):
        result = self.svc.simulate(
            self._body(
                mode="save_to_capital",
                life_expectancy=None,
                target_monthly_income=None,
                capital_at_retirement=500000.0,
                annual_return=5.0,
            )
        )
        self.assertAlmostEqual(result.monthly_contribution, 283.25, places=2)
        self.assertEqual(len(result.schedule), 385)
        self.assertAlmostEqual(result.schedule[-1].balance, 500000.0, places=2)

    def test_save_to_income(self):
        result = self.svc.simulate(self._body())
        self.assertAlmostEqual(result.capital_at_retirement, 413848.92, places=2)
        self.assertAlmostEqual(result.monthly_contribution, 190.02, places=2)
        self.assertEqual(len(result.schedule), 661)
        self.assertAlmostEqual(result.schedule[-1].balance, 0.0, places=2)

    def test_zero_return(self):
        result = self.svc.simulate(
            self._body(
                mode="income_from_capital",
                current_age=None,
                current_savings=None,
                target_monthly_income=None,
                capital_at_retirement=500000.0,
                annual_return=0.0,
            )
        )
        self.assertAlmostEqual(result.monthly_income, 1811.59, places=2)

    def test_savings_already_cover_the_target(self):
        result = self.svc.simulate(
            self._body(
                mode="save_to_capital",
                life_expectancy=None,
                target_monthly_income=None,
                current_savings=600000.0,
                capital_at_retirement=500000.0,
            )
        )
        self.assertEqual(result.monthly_contribution, 0.0)
        self.assertIn("savings_already_cover_target", result.warnings)

    def test_rejects_a_horizon_that_ends_before_retirement(self):
        with self.assertRaises(ValueError):
            self._body(life_expectancy=67)

    def test_rejects_retirement_before_the_current_age(self):
        with self.assertRaises(ValueError):
            self._body(
                mode="save_to_capital",
                current_age=67,
                life_expectancy=None,
                target_monthly_income=None,
                capital_at_retirement=500000.0,
            )

    def test_rejects_a_return_above_the_range(self):
        with self.assertRaises(ValueError):
            self._body(annual_return=40.0)

    def test_rejects_a_missing_mode_field(self):
        with self.assertRaises(ValueError):
            self._body(target_monthly_income=None)


class TestRetirementScenarios(unittest.TestCase):
    def setUp(self):
        from services import retirement_svc

        self.svc = retirement_svc
        self.db = in_memory_db()
        self.patcher = patch("services.retirement_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def tearDown(self):
        self.db.close()

    def _body(self, name: str = "Early retirement", **overrides):
        from models import RetirementScenarioBody

        values: dict[str, Any] = {
            "name": name,
            "mode": "save_to_income",
            "current_age": 35,
            "retirement_age": 67,
            "life_expectancy": 90,
            "current_savings": 50000.0,
            "target_monthly_income": 2500.0,
            "annual_return": 5.0,
        }
        values.update(overrides)
        return RetirementScenarioBody(**values)

    def test_create_list_update_delete(self):
        created = self.svc.create_scenario(self._body())
        self.assertEqual(created.name, "Early retirement")
        self.assertEqual(len(self.svc.list_scenarios()), 1)

        updated = self.svc.update_scenario(created.id, self._body(name="Later retirement"))
        self.assertEqual(updated.name, "Later retirement")

        self.svc.delete_scenario(created.id)
        self.assertEqual(self.svc.list_scenarios(), [])

    def test_duplicate_name_is_rejected(self):
        from services.retirement_svc import RetirementValidationError

        self.svc.create_scenario(self._body())
        with self.assertRaises(RetirementValidationError):
            self.svc.create_scenario(self._body())

    def test_unknown_scenario_is_not_found(self):
        from services.retirement_svc import RetirementNotFound

        with self.assertRaises(RetirementNotFound):
            self.svc.update_scenario(99, self._body())
        with self.assertRaises(RetirementNotFound):
            self.svc.delete_scenario(99)

    def test_scenarios_are_profile_scoped(self):
        self.svc.create_scenario(self._body())
        self.db.execute("INSERT INTO profiles (id, name) VALUES (2, 'Other')")
        self.db.profile_id = 2
        self.assertEqual(self.svc.list_scenarios(), [])
