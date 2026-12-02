import sqlite3
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import patch

from db.connection import ProfileScopedConnection

SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"

DEBT = {
    "principal": 10000.0,
    "start_date": "2026-01-01",
    "day_count": "monthly",
    "status": "active",
    "maturity_date": "2027-01-01",
    "term_months": 12,
    "installment_mode": "manual",
    "installment_amount": None,
    "principal_per_installment": None,
    "rate_reset_mode": "recalculate_installment",
}


def in_memory_db() -> ProfileScopedConnection:
    conn: ProfileScopedConnection = sqlite3.connect(
        ":memory:", factory=ProfileScopedConnection, check_same_thread=False
    )
    conn.profile_id = 1
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute("INSERT INTO profiles (id, name) VALUES (1, 'Default')")
    conn.execute("INSERT INTO currencies (code, base_code, rate, timestamp) VALUES ('EUR', 'EUR', 1.0, '2025-01-01')")
    conn.execute("INSERT INTO entities (id, name, entity_type, profile_id) VALUES (1, 'Bank', 'BANK', 1)")
    conn.commit()
    return conn


class TestDebtAccrual(unittest.TestCase):
    def setUp(self):
        from services import debt_svc

        self.svc = debt_svc

    def test_monthly_full_month(self):
        interest = self.svc._interest_between(
            DEBT,
            [{"effective_from": "2026-01-01", "annual_rate": 12.0}],
            10000.0,
            date(2026, 1, 1),
            date(2026, 2, 1),
        )
        self.assertAlmostEqual(interest, 100.0, places=6)

    def test_actual_365(self):
        debt = {**DEBT, "day_count": "actual_365"}
        interest = self.svc._interest_between(
            debt,
            [{"effective_from": "2026-01-01", "annual_rate": 12.0}],
            10000.0,
            date(2026, 1, 1),
            date(2026, 2, 1),
        )
        self.assertAlmostEqual(interest, 10000 * 0.12 * 31 / 365, places=6)

    def test_thirty_360(self):
        debt = {**DEBT, "day_count": "thirty_360"}
        interest = self.svc._interest_between(
            debt,
            [{"effective_from": "2026-01-01", "annual_rate": 12.0}],
            10000.0,
            date(2026, 1, 1),
            date(2026, 2, 1),
        )
        self.assertAlmostEqual(interest, 100.0, places=6)

    def test_rate_change_mid_period(self):
        rates = [
            {"effective_from": "2026-01-01", "annual_rate": 12.0},
            {"effective_from": "2026-01-16", "annual_rate": 6.0},
        ]
        interest = self.svc._interest_between(DEBT, rates, 10000.0, date(2026, 1, 1), date(2026, 2, 1))
        expected = 10000 * 0.12 * (15 / 31) / 12 + 10000 * 0.06 * (16 / 31) / 12
        self.assertAlmostEqual(interest, expected, places=6)

    def test_zero_rate_accrues_nothing(self):
        interest = self.svc._interest_between(
            DEBT,
            [{"effective_from": "2026-01-01", "annual_rate": 0.0}],
            10000.0,
            date(2026, 1, 1),
            date(2026, 2, 1),
        )
        self.assertEqual(interest, 0.0)


class TestDebtService(unittest.TestCase):
    def setUp(self):
        from services import debt_svc

        self.svc = debt_svc
        self.db = in_memory_db()
        self.patcher = patch("services.debt_svc.get_db", return_value=self.db)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.currency_patcher = patch("services.currency_svc.get_db", return_value=self.db)
        self.currency_patcher.start()
        self.addCleanup(self.currency_patcher.stop)
        self.tx_patcher = patch("services.transaction_svc.get_db", return_value=self.db)
        self.tx_patcher.start()
        self.addCleanup(self.tx_patcher.stop)

    def tearDown(self):
        self.db.close()

    def _create(self, **overrides):
        from models import DebtCreate

        body = {
            "direction": "payable",
            "counterparty_name": "Bank",
            "currency": "EUR",
            "principal": 10000.0,
            "start_date": date(2026, 1, 1),
            "annual_rate": 12.0,
            "term_months": 12,
            "maturity_date": date(2027, 1, 1),
            "installment_mode": "manual",
            **overrides,
        }
        return self.svc.create(DebtCreate(**body))

    def test_create_writes_the_first_rate_and_pocket_transaction(self):
        debt = self._create(disbursement_mode="pocket", disbursement_entity_id=1, disbursement_date=date(2026, 1, 1))

        self.assertEqual(debt.status, "active")
        self.assertEqual(debt.current_rate, 12.0)
        self.assertEqual(len(debt.rates), 1)
        tx = self.db.execute("SELECT type, total_value FROM transactions").fetchone()
        self.assertEqual(tx["type"], "DEBT_IN")
        self.assertEqual(tx["total_value"], 10000.0)

    def test_receivable_disbursement_is_cash_out(self):
        debt = self._create(
            direction="receivable",
            counterparty_name="Ana",
            principal=500.0,
            disbursement_mode="pocket",
            disbursement_entity_id=1,
            disbursement_date=date(2026, 1, 1),
        )
        self.assertEqual(debt.outstanding_principal, 500.0)
        tx = self.db.execute("SELECT type, total_value FROM transactions").fetchone()
        self.assertEqual(tx["type"], "DEBT_OUT")

    def test_payment_splits_interest_first(self):
        from models import DebtPaymentBody

        self._create()
        result = self.svc.record_payment(
            1,
            DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=200.0),
        )
        payment = result.payments[0]
        self.assertAlmostEqual(payment.interest_amount, 100.0, places=2)
        self.assertAlmostEqual(payment.principal_amount, 100.0, places=2)
        self.assertAlmostEqual(result.outstanding_principal, 9900.0, places=2)
        tx = self.db.execute("SELECT type, total_value FROM transactions").fetchone()
        self.assertEqual(tx["type"], "DEBT_OUT")

    def test_principal_only_payment_skips_interest(self):
        from models import DebtPaymentBody

        self._create()
        result = self.svc.record_payment(
            1,
            DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=200.0, principal_only=True),
        )
        payment = result.payments[0]
        self.assertEqual(payment.interest_amount, 0.0)
        self.assertEqual(payment.principal_amount, 200.0)

    def test_payment_below_accrued_interest_is_rejected(self):
        from models import DebtPaymentBody

        self._create()
        with self.assertRaises(self.svc.DebtValidationError):
            self.svc.record_payment(1, DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=50.0))

    def test_full_payment_settles_and_delete_reopens(self):
        from models import DebtPaymentBody

        self._create()
        result = self.svc.record_payment(1, DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=10100.0))
        self.assertEqual(result.status, "settled")
        self.assertEqual(result.outstanding_principal, 0.0)

        reopened = self.svc.delete_payment(1, result.payments[0].id)
        self.assertEqual(reopened.status, "active")
        self.assertEqual(reopened.outstanding_principal, 10000.0)

    def test_settle_keeps_the_override_as_adjustment(self):
        from models import DebtSettleBody

        self._create()
        result = self.svc.settle(1, DebtSettleBody(settled_at=date(2026, 2, 1), entity_id=1, amount=10150.0))
        self.assertEqual(result.status, "settled")
        self.assertAlmostEqual(result.settlement_adjustment, 50.0, places=2)
        self.assertAlmostEqual(result.payments[0].interest_amount, 100.0, places=2)

    def test_equal_payment_projects_an_annuity(self):
        debt = self._create(installment_mode="equal_payment", installment_amount=None)
        self.assertIsNotNone(debt.next_payment_date)
        self.assertGreater(debt.next_payment_amount or 0, 800.0)

    def test_create_with_cadence_writes_a_schedule(self):
        self._create(payment_periodicity="MONTHLY", payment_entity_id=1)
        schedule = self.db.execute("SELECT * FROM schedules WHERE debt_id = 1").fetchone()
        self.assertIsNotNone(schedule)
        self.assertEqual(schedule["type"], "DEBT_OUT")
        self.assertEqual(schedule["periodicity_type"], "MONTHLY")

    def test_scheduled_payment_records_the_payment(self):
        from models import DebtPaymentKind

        self._create()
        schedule = {
            "id": 1,
            "debt_id": 1,
            "entity_id": 1,
            "currency": "EUR",
            "total_value": 200.0,
            "notes": None,
        }
        tx_id = self.svc.scheduled_payment(self.db, schedule, date(2026, 2, 1), "2026-01-31T15:00:00")
        self.assertIsNotNone(tx_id)
        detail = self.svc.get(1)
        self.assertEqual(len(detail.payments), 1)
        self.assertEqual(detail.payments[0].amount, 200.0)
        self.assertEqual(detail.payments[0].kind, DebtPaymentKind.REGULAR)

    def test_scheduled_payment_uses_a_plan_entry(self):
        from models import DebtPlanEntryBody, DebtPlanImport

        self._create()
        self.svc.import_plan(
            1,
            DebtPlanImport(
                entries=[
                    DebtPlanEntryBody(
                        due_date=date(2026, 2, 1),
                        payment_amount=250.0,
                        principal_amount=150.0,
                        interest_amount=100.0,
                    )
                ]
            ),
        )
        schedule = {"id": 1, "debt_id": 1, "entity_id": 1, "currency": "EUR", "total_value": 999.0}
        self.svc.scheduled_payment(self.db, schedule, date(2026, 2, 1), "2026-01-31T15:00:00")
        payment = self.svc.get(1).payments[0]
        self.assertEqual(payment.amount, 250.0)
        self.assertEqual(payment.principal_amount, 150.0)
        self.assertIsNotNone(payment.plan_entry_id)

    def test_scheduled_payment_skips_a_closed_debt(self):
        from models import DebtCancelBody

        self._create()
        self.svc.cancel(1, DebtCancelBody(cancelled_at=date(2026, 1, 15)))
        schedule = {"id": 1, "debt_id": 1, "entity_id": 1, "currency": "EUR", "total_value": 200.0}
        self.assertIsNone(self.svc.scheduled_payment(self.db, schedule, date(2026, 2, 1), "2026-01-31T15:00:00"))

    def test_editing_the_transaction_recomputes_the_split(self):
        from datetime import datetime

        from models import DebtPaymentBody, TransactionCreate, TransactionType
        from services import transaction_svc

        self._create()
        detail = self.svc.record_payment(1, DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=200.0))
        tx_id = detail.payments[0].transaction_id
        transaction_svc.update(
            tx_id,
            TransactionCreate(
                timestamp=datetime(2026, 3, 1),
                type=TransactionType.DEBT_OUT,
                entity_id=1,
                currency="EUR",
                total_value=300.0,
            ),
        )
        payment = self.svc.get(1).payments[0]
        self.assertEqual(payment.amount, 300.0)
        self.assertAlmostEqual(payment.interest_amount, 200.0, places=2)

    def test_deleting_the_transaction_unlinks_and_reopens(self):
        from models import DebtPaymentBody
        from services import transaction_svc

        self._create()
        detail = self.svc.record_payment(1, DebtPaymentBody(paid_at=date(2026, 2, 1), entity_id=1, amount=10100.0))
        self.assertEqual(detail.status, "settled")
        transaction_svc.delete(detail.payments[0].transaction_id)
        reopened = self.svc.get(1)
        self.assertEqual(reopened.status, "active")
        self.assertEqual(reopened.payments, [])
        self.assertEqual(reopened.outstanding_principal, 10000.0)

    def test_summary_groups_by_direction(self):
        self._create()
        self._create(
            direction="receivable",
            counterparty_name="Ana",
            principal=500.0,
            disbursement_mode="none",
        )
        summary = self.svc.summary("EUR")
        self.assertEqual(summary.payable, 10000.0)
        self.assertEqual(summary.receivable, 500.0)
        self.assertEqual(summary.payable_count, 1)
        self.assertEqual(summary.receivable_count, 1)


class TestDebtSimulation(unittest.TestCase):
    def setUp(self):
        from services import debt_svc

        self.svc = debt_svc

    def _body(self, **overrides):
        from models import DebtSimulation

        values: dict[str, Any] = {
            "principal": 12000.0,
            "start_date": date(2026, 1, 1),
            "annual_rate": 12.0,
            "term_months": 12,
            "installment_mode": "equal_payment",
            "day_count": "monthly",
        }
        values.update(overrides)
        return DebtSimulation(**values)

    def test_equal_payment_repays_the_principal(self):
        rows = self.svc.simulate(self._body())
        self.assertEqual(len(rows), 12)
        self.assertAlmostEqual(sum(row["principal_amount"] for row in rows), 12000.0, places=2)
        self.assertAlmostEqual(rows[0]["interest_amount"], 120.0, places=2)
        self.assertAlmostEqual(rows[-1]["balance"], 0.0, places=2)

    def test_zero_rate_is_all_principal(self):
        rows = self.svc.simulate(self._body(annual_rate=0))
        self.assertEqual(len(rows), 12)
        self.assertAlmostEqual(sum(row["interest_amount"] for row in rows), 0.0)
        self.assertAlmostEqual(rows[0]["principal_amount"], 1000.0, places=2)

    def test_equal_principal_uses_the_fixed_amount(self):
        rows = self.svc.simulate(self._body(installment_mode="equal_principal", principal_per_installment=1000.0))
        self.assertEqual(len(rows), 12)
        self.assertAlmostEqual(rows[0]["principal_amount"], 1000.0, places=2)

    def test_rejects_a_non_positive_principal(self):
        from models import DebtSimulation

        with self.assertRaises(ValueError):
            DebtSimulation(principal=0, start_date=date(2026, 1, 1), annual_rate=5)
