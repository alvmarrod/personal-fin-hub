import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from models import RetirementMode, RetirementResult, RetirementScenario
from routes.retirement import router
from services.retirement_svc import RetirementNotFound, RetirementValidationError

app = FastAPI()
app.include_router(router, prefix="/api/v1")
client = TestClient(app)

BODY = {
    "mode": "save_to_income",
    "current_age": 35,
    "retirement_age": 67,
    "life_expectancy": 90,
    "current_savings": 50000.0,
    "target_monthly_income": 2500.0,
    "annual_return": 5.0,
}


def _result() -> RetirementResult:
    return RetirementResult(
        mode=RetirementMode.SAVE_TO_INCOME,
        retirement_age=67,
        life_expectancy=90,
        annual_return=5.0,
        capital_at_retirement=413848.92,
        monthly_contribution=190.02,
        monthly_income=2500.0,
    )


def _scenario(scenario_id: int = 1) -> RetirementScenario:
    now = datetime(2026, 12, 2, tzinfo=UTC)
    return RetirementScenario(
        id=scenario_id,
        name="Early retirement",
        mode=RetirementMode.SAVE_TO_INCOME,
        current_age=35,
        retirement_age=67,
        life_expectancy=90,
        current_savings=50000.0,
        target_monthly_income=2500.0,
        annual_return=5.0,
        created_at=now,
        updated_at=now,
    )


class RetirementRoutesTest(unittest.TestCase):
    def test_simulate(self):
        with patch("routes.retirement.retirement_svc.simulate", return_value=_result()) as simulate:
            resp = client.post("/api/v1/retirement/simulate", json=BODY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["monthly_contribution"], 190.02)
        self.assertEqual(simulate.call_args.args[0].mode, RetirementMode.SAVE_TO_INCOME)

    def test_simulate_validation(self):
        body = {**BODY}
        body.pop("target_monthly_income")
        resp = client.post("/api/v1/retirement/simulate", json=body)
        self.assertEqual(resp.status_code, 422)

    def test_list_scenarios(self):
        with patch("routes.retirement.retirement_svc.list_scenarios", return_value=[_scenario()]):
            resp = client.get("/api/v1/retirement/scenarios")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()[0]["name"], "Early retirement")

    def test_create_scenario(self):
        with patch("routes.retirement.retirement_svc.create_scenario", return_value=_scenario()) as create:
            resp = client.post("/api/v1/retirement/scenarios", json={**BODY, "name": "Early retirement"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(create.call_args.args[0].name, "Early retirement")

    def test_create_duplicate_name_maps_to_422(self):
        with patch(
            "routes.retirement.retirement_svc.create_scenario",
            side_effect=RetirementValidationError("duplicate"),
        ):
            resp = client.post("/api/v1/retirement/scenarios", json={**BODY, "name": "Early retirement"})
        self.assertEqual(resp.status_code, 422)

    def test_update_scenario(self):
        with patch("routes.retirement.retirement_svc.update_scenario", return_value=_scenario()) as update:
            resp = client.put("/api/v1/retirement/scenarios/1", json={**BODY, "name": "Later"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(update.call_args.args[1].name, "Later")

    def test_update_unknown_scenario(self):
        with patch(
            "routes.retirement.retirement_svc.update_scenario",
            side_effect=RetirementNotFound("missing"),
        ):
            resp = client.put("/api/v1/retirement/scenarios/9", json={**BODY, "name": "Later"})
        self.assertEqual(resp.status_code, 404)

    def test_delete_scenario(self):
        with patch("routes.retirement.retirement_svc.delete_scenario", return_value=None):
            resp = client.delete("/api/v1/retirement/scenarios/1")
        self.assertEqual(resp.status_code, 204)

    def test_delete_unknown_scenario(self):
        with patch(
            "routes.retirement.retirement_svc.delete_scenario",
            side_effect=RetirementNotFound("missing"),
        ):
            resp = client.delete("/api/v1/retirement/scenarios/9")
        self.assertEqual(resp.status_code, 404)
