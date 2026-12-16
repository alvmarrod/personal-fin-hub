"""Tests for tax liabilities: CRUD and the computed-vs-confirmed engine path."""

import sqlite3
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.tax_bases import router as tax_bases_router
from routes.tax_liabilities import router as tax_liabilities_router
from services.tax_engine import (
    compute_fiscal_year,
    get_confirmed_tax_map,
    get_tax_definitions,
    get_tax_liabilities,
    resolve_annual_liabilities,
)

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"


def in_memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    return conn


test_app = FastAPI()
test_app.include_router(tax_liabilities_router, prefix="/api/v1")
test_app.include_router(tax_bases_router, prefix="/api/v1")
client = TestClient(test_app)


class TestTaxLiabilityCRUD(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()
        self.conn.execute("INSERT INTO profiles (id, name) VALUES (1, 'Default')")
        self.conn.execute("INSERT INTO tax_definitions (slug, name) VALUES ('tasa_tobin', 'Tasa Tobin')")
        self.conn.commit()
        self.patcher = patch("services.tax_catalog_svc.get_db", return_value=self.conn)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.conn.close()

    def _payload(self, **overrides):
        payload = {
            "ruleset_key": "spain",
            "tax_definition_id": 1,
            "country_code": "es",
            "year_start": None,
            "rate": 0.002,
        }
        payload.update(overrides)
        return payload

    def test_crud_roundtrip_and_country_normalized(self):
        resp = client.post("/api/v1/tax-liabilities", json=self._payload())
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(data["country_code"], "ES")
        self.assertEqual(data["tax_definition_slug"], "tasa_tobin")
        liability_id = data["id"]

        got = client.get(f"/api/v1/tax-liabilities/{liability_id}")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["ruleset_key"], "spain")

        updated = client.put(
            f"/api/v1/tax-liabilities/{liability_id}",
            json=self._payload(country_code="JP", rate=None),
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["country_code"], "JP")
        self.assertIsNone(updated.json()["rate"])

        listing = client.get("/api/v1/tax-liabilities")
        self.assertEqual(len(listing.json()), 1)

        self.assertEqual(client.delete(f"/api/v1/tax-liabilities/{liability_id}").status_code, 204)
        self.assertEqual(client.get(f"/api/v1/tax-liabilities/{liability_id}").status_code, 404)

    def test_duplicate_identity_returns_409(self):
        self.assertEqual(client.post("/api/v1/tax-liabilities", json=self._payload()).status_code, 201)
        duplicate = client.post("/api/v1/tax-liabilities", json=self._payload(country_code="ES"))
        self.assertEqual(duplicate.status_code, 409)

    def test_invalid_rate_and_definition_rejected(self):
        bad_rate = client.post("/api/v1/tax-liabilities", json=self._payload(rate=1.5))
        self.assertEqual(bad_rate.status_code, 422)
        missing_def = client.post("/api/v1/tax-liabilities", json=self._payload(tax_definition_id=999))
        self.assertEqual(missing_def.status_code, 422)

    def test_delete_cascades_its_tax_base(self):
        created = client.post("/api/v1/tax-liabilities", json=self._payload(rate=None)).json()
        base = client.post(
            "/api/v1/tax-bases",
            json={
                "liability_id": created["id"],
                "computation": "progressive",
                "categories": ["dividends"],
                "rates": [{"from_amount": 0, "to_amount": None, "rate": 0.19}],
            },
        )
        self.assertEqual(base.status_code, 201)
        self.assertEqual(base.json()["name"], "Tasa Tobin")
        base_id = base.json()["id"]

        self.assertEqual(client.delete(f"/api/v1/tax-liabilities/{created['id']}").status_code, 204)
        self.assertEqual(client.get(f"/api/v1/tax-bases/{base_id}").status_code, 404)


class TestLiabilityEngine(unittest.TestCase):
    def setUp(self):
        self.conn = in_memory_db()

    def tearDown(self):
        self.conn.close()

    def _definition(self, slug, name):
        return self.conn.execute("INSERT INTO tax_definitions (slug, name) VALUES (?, ?)", (slug, name)).lastrowid

    def _liability(self, ruleset, definition_id, country=None, rate=None):
        return self.conn.execute(
            "INSERT INTO tax_liabilities (ruleset_key, tax_definition_id, country_code, rate) VALUES (?, ?, ?, ?)",
            (ruleset, definition_id, country, rate),
        ).lastrowid

    def test_computed_includes_annual_and_per_operation_liabilities(self):
        savings = self._definition("spain_savings", "Spain savings")
        tobin = self._definition("tasa_tobin", "Tasa Tobin")
        manual = self._definition("foreign_withholding", "Foreign withholding")

        savings_liability = self._liability("spain", savings, "ES")
        tobin_liability = self._liability("spain", tobin, "ES", 0.005)
        base_id = self.conn.execute(
            """INSERT INTO tax_bases (ruleset_key, name, computation, liability_id)
               VALUES ('spain', 'Spain savings', 'progressive', ?)""",
            (savings_liability,),
        ).lastrowid
        self.conn.execute("INSERT INTO tax_base_categories (tax_base_id, category) VALUES (?, 'dividends')", (base_id,))
        self.conn.execute(
            "INSERT INTO tax_base_rates (tax_base_id, from_amount, to_amount, rate) VALUES (?, 0, NULL, 0.19)",
            (base_id,),
        )
        self.conn.execute(
            """INSERT INTO transaction_taxes
                   (transaction_id, tax_definition_id, country_code, tax_amount, currency)
               VALUES (1, ?, 'JP', 5.0, 'EUR')""",
            (manual,),
        )
        self.conn.commit()

        item = {
            "transaction_id": 1,
            "category": "dividends",
            "timestamp": datetime(2025, 8, 1, tzinfo=UTC),
            "taxable_amount": 200.0,
            "native_amount": 200.0,
            "fiscal_rule": "spain",
            "currency": "EUR",
        }
        definitions = get_tax_definitions(self.conn)
        liabilities = get_tax_liabilities(self.conn)
        annual = resolve_annual_liabilities(self.conn, "spain", 2025)
        result = compute_fiscal_year(
            [item],
            None,
            [],
            [],
            definitions,
            get_confirmed_tax_map(self.conn),
            lambda amount, currency, at: amount,
            "EUR",
            liabilities=liabilities,
            annual_liabilities=annual,
        )
        # 200 × 19% annual savings + 200 × 0.5% Tasa Tobin
        self.assertAlmostEqual(result.tax_owed["dividends"], 38.0, places=4)
        self.assertAlmostEqual(result.total_tax_owed, 39.0, places=4)
        self.assertEqual(result.computed_by_country, {"ES": 39.0})
        self.assertEqual(result.confirmed_by_country, {"JP": 5.0})

        self.assertAlmostEqual(result.per_item[0].tax_owed, 38.0, places=4)
        lines = {line.tax_definition_id: line for line in result.per_item[0].taxes}
        self.assertNotIn(savings, lines)
        self.assertEqual(lines[tobin].liability_id, tobin_liability)
        self.assertEqual(lines[tobin].country_code, "ES")
        self.assertAlmostEqual(lines[tobin].computed, 1.0, places=4)
        self.assertEqual(lines[manual].liability_id, None)
        self.assertEqual(lines[manual].country_code, "JP")
        self.assertEqual(lines[manual].confirmed, 5.0)


if __name__ == "__main__":
    unittest.main()
