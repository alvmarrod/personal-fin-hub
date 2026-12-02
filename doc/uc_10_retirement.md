# Tier 10 — Retirement Planning

Operations for the retirement simulator. The engine is pure: it reads no
portfolio data and writes no transactions. Named scenarios are the only stored
data.

All use cases are implemented (BE 0.38.0 / FE 0.44.0). See `doc/plans/retirement.md` for the full design and
`doc/calculations/finance.md` §18 for the formulas.

> **Value basis**: every amount is in today's money. The annual return is a real
> return, above inflation.

---

## UC-59: Simulate income from capital

**Status**: ✅ implemented (BE 0.38.0 / FE 0.44.0).

**Trigger**: The user has a capital at retirement and wants the monthly income it
can support until a given age.

**Modeling decision**:

- The calculation is a pure retirement-phase annuity. There is no accumulation
  phase.
- The user enters the capital at retirement, the retirement age, the life
  expectancy and the annual real return.
- The result is the constant monthly withdrawal that brings the balance to zero
  at the life expectancy.
- Withdrawals happen at the end of each month.
- A 0% return is valid and gives `capital / months`.
- The result is not stored. It is derived on request.

**Inputs**: `capital_at_retirement`, `retirement_age`, `life_expectancy`,
`annual_return`.

**Outputs**: `monthly_income`, the retirement schedule, the total withdrawn and
the total growth.

**Formula**: `W = K * i / (1 - (1 + i)^-m)` in `doc/calculations/finance.md` §18.

**Validation**:

- `capital_at_retirement > 0`.
- `life_expectancy > retirement_age`.
- Ages between 0 and 120.
- `annual_return` between -20% and 30%.

**Entities affected**: none.

**API** (planned): `POST /retirement/simulate` with
`mode = "income_from_capital"`.

**UI pages** (planned): `/retirement` under Analysis.

**See**: `doc/plans/retirement.md`, `doc/subsystems/views/retirement.md`.

---

## UC-60: Simulate capital required for income

**Status**: ✅ implemented (BE 0.38.0 / FE 0.44.0).

**Trigger**: The user wants a monthly income in retirement and needs the capital
that funds it until a given age.

**Modeling decision**:

- The calculation is the inverse of UC-59.
- The user enters the desired monthly income, the retirement age, the life
  expectancy and the annual real return.
- The result is the capital required at retirement. It is not stored.
- The same monthly and end-of-month conventions apply.

**Inputs**: `target_monthly_income`, `retirement_age`, `life_expectancy`,
`annual_return`.

**Outputs**: `capital_at_retirement`, the retirement schedule, the total withdrawn
and the total growth.

**Formula**: `K = W * (1 - (1 + i)^-m) / i` in
`doc/calculations/finance.md` §18.

**Validation**:

- `target_monthly_income > 0`.
- `life_expectancy > retirement_age`.
- Ages between 0 and 120.
- `annual_return` between -20% and 30%.

**Entities affected**: none.

**API** (planned): `POST /retirement/simulate` with
`mode = "capital_for_income"`.

**UI pages** (planned): `/retirement` under Analysis.

**See**: `doc/plans/retirement.md`, `doc/subsystems/views/retirement.md`.

---

## UC-61: Simulate monthly saving to reach a target capital

**Status**: ✅ implemented (BE 0.38.0 / FE 0.44.0).

**Trigger**: The user wants a capital at retirement and needs the monthly saving
from today.

**Modeling decision**:

- The calculation is a pure accumulation-phase annuity.
- The user enters the current age, the retirement age, the current savings, the
  target capital and the annual real return.
- The result is the constant monthly contribution that reaches the target at
  retirement.
- Contributions happen at the end of each month.
- If the current savings already reach the target, the result is 0 and the API
  returns the `savings_already_cover_target` warning.
- The result is not stored.

**Inputs**: `current_age`, `retirement_age`, `current_savings`,
`capital_at_retirement`, `annual_return`.

**Outputs**: `monthly_contribution`, the accumulation schedule, the total
contributed and the total growth.

**Formula**: `C = (K - S0 * (1 + i)^n) * i / ((1 + i)^n - 1)` in
`doc/calculations/finance.md` §18.

**Validation**:

- `retirement_age > current_age`.
- `current_savings >= 0`.
- `capital_at_retirement > 0`.
- Ages between 0 and 120.
- `annual_return` between -20% and 30%.

**Entities affected**: none.

**API** (planned): `POST /retirement/simulate` with
`mode = "save_to_capital"`.

**UI pages** (planned): `/retirement` under Analysis.

**See**: `doc/plans/retirement.md`, `doc/subsystems/views/retirement.md`.

---

## UC-62: Simulate monthly saving to reach a target income

**Status**: ✅ implemented (BE 0.38.0 / FE 0.44.0).

**Trigger**: The user wants a monthly income in retirement and needs the monthly
saving from today.

**Modeling decision**:

- The calculation combines UC-60 and UC-61. First it finds the capital required
  for the income, then the contribution required for that capital.
- The user enters the current age, the retirement age, the life expectancy, the
  current savings, the desired monthly income and the annual real return.
- The result is the constant monthly contribution. The required capital is also
  returned.
- The same monthly and end-of-month conventions apply.
- The result is not stored.

**Inputs**: `current_age`, `retirement_age`, `life_expectancy`,
`current_savings`, `target_monthly_income`, `annual_return`.

**Outputs**: `capital_at_retirement`, `monthly_contribution`, the accumulation and
retirement schedule, the total contributed, the total withdrawn and the total
growth.

**Formula**: UC-60 for `K`, then UC-61 for `C`, in
`doc/calculations/finance.md` §18.

**Validation**:

- `retirement_age > current_age`.
- `life_expectancy > retirement_age`.
- `current_savings >= 0`.
- `target_monthly_income > 0`.
- Ages between 0 and 120.
- `annual_return` between -20% and 30%.

**Entities affected**: none.

**API** (planned): `POST /retirement/simulate` with
`mode = "save_to_income"`.

**UI pages** (planned): `/retirement` under Analysis.

**See**: `doc/plans/retirement.md`, `doc/subsystems/views/retirement.md`.

---

## UC-63: Save and manage retirement scenarios

**Status**: ✅ implemented (BE 0.38.0 / FE 0.44.0).

**Trigger**: The user wants to keep a simulation and load it later.

**Modeling decision**:

- A saved scenario stores the mode and the inputs. It never stores results.
- Loading a scenario fills the form and runs `POST /retirement/simulate` again.
  The result always comes from the current engine.
- Names are unique per profile. The name is required, trimmed and 1 to 80
  characters.
- The table is profile-scoped. Profile deletion removes its rows.
- The simulation itself stays stateless.
- No currency is stored. Amounts are in the display currency at load time.
- No side-by-side comparison in v1.

**Inputs**: `name`, `mode`, and the mode-specific inputs.

**Outputs**: the saved scenario row.

**Entities affected**: `retirement_scenarios` (read and write).

**API** (planned):

- `GET /retirement/scenarios`
- `POST /retirement/scenarios`
- `PUT /retirement/scenarios/{id}`
- `DELETE /retirement/scenarios/{id}`

**UI pages** (planned): `/retirement` — saved-scenarios card and save modal.

**Validation**:

- A duplicate name returns 422.
- The mode-specific validation of `POST /retirement/simulate` applies.
- Deleting an unknown id returns 404.

**See**: `doc/plans/retirement.md`, `doc/subsystems/database.md`.
