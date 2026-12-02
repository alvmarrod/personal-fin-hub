"""Retirement simulation engine and saved-scenario service.

The simulation is pure: it reads no portfolio data and writes no transactions.
All amounts are in today's money with a real annual return. See
``doc/plans/retirement.md`` and ``doc/calculations/finance.md`` §18.
"""

import sqlite3

from db import queries
from db.connection import get_db
from models import (
    RetirementMode,
    RetirementResult,
    RetirementScenario,
    RetirementScenarioBody,
    RetirementScheduleRow,
    RetirementSimulation,
)


class RetirementError(Exception):
    """Base class for retirement failures."""


class RetirementNotFound(RetirementError):
    pass


class RetirementValidationError(RetirementError):
    pass


def _r(value: float) -> float:
    return round(value + 0.0, 2)


def _monthly_rate(annual_return: float) -> float:
    return (1 + annual_return / 100) ** (1 / 12) - 1


def _income_from_capital(capital: float, rate: float, months: int) -> float:
    if months <= 0:
        return 0.0
    if abs(rate) < 1e-12:
        return capital / months
    return capital * rate / (1 - (1 + rate) ** -months)


def _num(value: float | None) -> float:
    assert value is not None
    return float(value)


def _int(value: int | None) -> int:
    assert value is not None
    return int(value)


def _capital_for_income(income: float, rate: float, months: int) -> float:
    if months <= 0:
        return 0.0
    if abs(rate) < 1e-12:
        return income * months
    return income * (1 - (1 + rate) ** -months) / rate


def _contribution(target: float, savings: float, rate: float, months: int) -> float:
    if months <= 0:
        return 0.0
    if abs(rate) < 1e-12:
        return max(0.0, (target - savings) / months)
    growth = (1 + rate) ** months
    return max(0.0, (target - savings * growth) * rate / (growth - 1))


def _age(start_age: int, month: int) -> float:
    return round(start_age + month / 12, 4)


def _row(age: float, phase: str, balance: float, contribution: float, withdrawal: float, growth: float) -> dict:
    return {
        "age": age,
        "phase": phase,
        "balance": _r(balance),
        "contribution": _r(contribution),
        "withdrawal": _r(withdrawal),
        "growth": _r(growth),
    }


def _accumulation_rows(
    savings: float, contribution: float, rate: float, start_age: int, months: int
) -> tuple[list[dict], float, float]:
    rows = [_row(float(start_age), "accumulation", savings, 0.0, 0.0, 0.0)]
    balance = savings
    total_contributions = 0.0
    total_growth = 0.0
    for month in range(1, months + 1):
        growth = balance * rate
        balance = balance + growth + contribution
        total_contributions += contribution
        total_growth += growth
        rows.append(_row(_age(start_age, month), "accumulation", balance, contribution, 0.0, growth))
    if abs(balance) < 0.01:
        rows[-1]["balance"] = 0.0
    return rows, total_contributions, total_growth


def _retirement_rows(
    capital: float, income: float, rate: float, start_age: int, months: int
) -> tuple[list[dict], float, float]:
    rows = [_row(float(start_age), "retirement", capital, 0.0, 0.0, 0.0)]
    balance = capital
    total_withdrawals = 0.0
    total_growth = 0.0
    for month in range(1, months + 1):
        growth = balance * rate
        balance = balance + growth - income
        total_withdrawals += income
        total_growth += growth
        rows.append(_row(_age(start_age, month), "retirement", balance, 0.0, income, growth))
    if abs(balance) < 0.01:
        rows[-1]["balance"] = 0.0
    return rows, total_withdrawals, total_growth


def simulate(body: RetirementSimulation) -> RetirementResult:
    """Run one retirement simulation. Pure: no database access."""
    rate = _monthly_rate(body.annual_return)
    mode = body.mode
    warnings: list[str] = []
    capital: float | None = None
    contribution: float | None = None
    income: float | None = None
    total_contributions = 0.0
    total_withdrawals = 0.0
    total_growth = 0.0
    schedule: list[dict] = []

    if mode == RetirementMode.INCOME_FROM_CAPITAL:
        capital = _num(body.capital_at_retirement)
        months = (_int(body.life_expectancy) - body.retirement_age) * 12
        income = _income_from_capital(capital, rate, months)
        schedule, total_withdrawals, total_growth = _retirement_rows(capital, income, rate, body.retirement_age, months)
    elif mode == RetirementMode.CAPITAL_FOR_INCOME:
        months = (_int(body.life_expectancy) - body.retirement_age) * 12
        income = _num(body.target_monthly_income)
        capital = _capital_for_income(income, rate, months)
        schedule, total_withdrawals, total_growth = _retirement_rows(capital, income, rate, body.retirement_age, months)
    elif mode == RetirementMode.SAVE_TO_CAPITAL:
        months = (body.retirement_age - _int(body.current_age)) * 12
        capital = _num(body.capital_at_retirement)
        contribution = _contribution(capital, _num(body.current_savings), rate, months)
        if contribution <= 0.005:
            contribution = 0.0
            warnings.append("savings_already_cover_target")
        schedule, total_contributions, total_growth = _accumulation_rows(
            _num(body.current_savings), contribution, rate, _int(body.current_age), months
        )
    else:
        months_accumulation = (body.retirement_age - _int(body.current_age)) * 12
        months_retirement = (_int(body.life_expectancy) - body.retirement_age) * 12
        income = _num(body.target_monthly_income)
        capital = _capital_for_income(income, rate, months_retirement)
        contribution = _contribution(capital, _num(body.current_savings), rate, months_accumulation)
        if contribution <= 0.005:
            contribution = 0.0
            warnings.append("savings_already_cover_target")
        if contribution > income:
            warnings.append("contribution_exceeds_income")
        accumulation, total_contributions, accumulation_growth = _accumulation_rows(
            _num(body.current_savings), contribution, rate, _int(body.current_age), months_accumulation
        )
        retirement, total_withdrawals, retirement_growth = _retirement_rows(
            capital, income, rate, body.retirement_age, months_retirement
        )
        schedule = accumulation + retirement[1:]
        total_growth = accumulation_growth + retirement_growth

    return RetirementResult(
        mode=mode,
        retirement_age=body.retirement_age,
        life_expectancy=body.life_expectancy,
        annual_return=body.annual_return,
        capital_at_retirement=_r(capital) if capital is not None else None,
        monthly_contribution=_r(contribution) if contribution is not None else None,
        monthly_income=_r(income) if income is not None else None,
        total_contributions=_r(total_contributions),
        total_withdrawals=_r(total_withdrawals),
        total_growth=_r(total_growth),
        warnings=warnings,
        schedule=[RetirementScheduleRow(**row) for row in schedule],
    )


def list_scenarios() -> list[RetirementScenario]:
    conn = get_db()
    return [RetirementScenario(**row) for row in queries.list_retirement_scenarios(conn)]


def get_scenario(scenario_id: int) -> RetirementScenario:
    conn = get_db()
    row = queries.get_retirement_scenario(conn, scenario_id)
    if row is None:
        raise RetirementNotFound(f"Retirement scenario {scenario_id} not found")
    return RetirementScenario(**row)


def create_scenario(body: RetirementScenarioBody) -> RetirementScenario:
    conn = get_db()
    try:
        scenario_id = queries.insert_retirement_scenario(conn, **body.model_dump())
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise RetirementValidationError("a scenario with that name already exists") from exc
    return get_scenario(scenario_id)


def update_scenario(scenario_id: int, body: RetirementScenarioBody) -> RetirementScenario:
    conn = get_db()
    if queries.get_retirement_scenario(conn, scenario_id) is None:
        raise RetirementNotFound(f"Retirement scenario {scenario_id} not found")
    try:
        queries.update_retirement_scenario(conn, scenario_id, **body.model_dump())
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise RetirementValidationError("a scenario with that name already exists") from exc
    return get_scenario(scenario_id)


def delete_scenario(scenario_id: int) -> None:
    conn = get_db()
    if queries.get_retirement_scenario(conn, scenario_id) is None:
        raise RetirementNotFound(f"Retirement scenario {scenario_id} not found")
    queries.delete_retirement_scenario(conn, scenario_id)
    conn.commit()
