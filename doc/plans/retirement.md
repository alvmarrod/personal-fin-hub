# Plan — Retirement Simulation

**Status**: implemented (BE 0.38.0 / FE 0.44.0).
**Source** (planned): `backend/services/retirement_svc.py`,
`backend/routes/retirement.py`, `frontend/src/routes/retirement/+page.svelte`.
**Depends on**: nothing. The simulation is independent from the portfolio and the
debt module.

## Purpose

Let a profile test four retirement questions with the same engine:

1. I have a capital at retirement. How much can I spend each month until I die?
2. I want a monthly income in retirement. How much capital do I need at retirement?
3. I want a capital at retirement. How much must I save each month from today?
4. I want a monthly income in retirement. How much must I save each month from today?

The user changes the inputs and the results update. The view is a simulator, not a
ledger. It does not create transactions, schedules or portfolio positions.

**Non-goals**

- No tax calculation. All amounts are before tax.
- No pension, social security or other retirement income. The simulation covers
  savings only.
- No inflation input. The return is a real return and every amount is in today's
  money.
- No sequence-of-returns risk. The return is constant for the whole timeline.
- No Monte Carlo or historical-return simulation.
- No inheritance target. The balance reaches zero at the end of the horizon.
- No automatic link to the portfolio. The user enters the amounts.
- No side-by-side scenario comparison.

## Glossary

| Term | Definition |
|---|---|
| **Accumulation phase** | From the current age to the retirement age. The user saves. |
| **Retirement phase** | From the retirement age to the life expectancy. The user spends. |
| **Current age** | The age today, in whole years. |
| **Retirement age** | The age when contributions stop and withdrawals start. |
| **Life expectancy** | The age at death. It is the end of the horizon. |
| **Horizon** | The number of months from today to the life expectancy. |
| **Current savings** | The money available today for this goal. |
| **Capital at retirement** | The balance on the retirement date. It is an input in modes 1 and 3 and a result in modes 2 and 4. |
| **Monthly contribution** | The money added at the end of each month in the accumulation phase. |
| **Monthly income** | The money withdrawn at the end of each month in the retirement phase. |
| **Annual return** | The effective annual investment return. The user enters a **real** return, above inflation. |
| **Real return** | The return after inflation. A 0% real return keeps the purchasing power of the money but does not grow it. |
| **Monthly rate** | The rate applied each month, derived from the annual return. |
| **Today's money** | Every amount in the simulation has the purchasing power of today. |
| **Depletion** | The balance reaches zero at the end of the horizon. Modes 1, 2 and 4 solve for exactly this. |
| **Scenario** | One simulation: a mode and its inputs. |
| **Saved scenario** | A named scenario stored for later. It stores the inputs, never the results. |
| **Funded** | The current savings and contributions reach the target capital at retirement. |

## Model

### Conventions

- All amounts are in today's money, in the global display currency.
- The annual return is a real return. The engine does not model inflation.
- One annual return applies to both phases.
- Compounding is monthly.
- Cash flows happen at the end of the month. The engine applies the monthly
  return to the opening balance, then adds a contribution or subtracts a
  withdrawal.
- Contributions and withdrawals are constant in real terms.
- The engine keeps full precision. The UI rounds to two decimals.
- The simulation does not depend on the profile timezone. Ages are whole years.

### Symbols

| Symbol | Meaning |
|---|---|
| `A` | Current age, in years |
| `R` | Retirement age, in years |
| `L` | Life expectancy (age at death), in years |
| `S0` | Current savings |
| `K` | Capital at retirement |
| `C` | Monthly contribution in the accumulation phase |
| `W` | Monthly income in the retirement phase |
| `r` | Annual real return, as a decimal |
| `i` | Monthly rate |
| `n` | Months in the accumulation phase |
| `m` | Months in the retirement phase |

### Formulas

```text
i = (1 + r)^(1/12) - 1
n = (R - A) * 12
m = (L - R) * 12

Accumulation:
K = S0 * (1 + i)^n + C * (((1 + i)^n - 1) / i)

Contribution:
C = (K - S0 * (1 + i)^n) * i / ((1 + i)^n - 1)

Retirement income:
W = K * i / (1 - (1 + i)^-m)

Required capital:
K = W * (1 - (1 + i)^-m) / i
```

The formulas are ordinary annuities: contributions and withdrawals happen at the
end of each month.

### Zero return

A 0% annual return means the money is saved, not invested. The monthly rate is 0.
The formulas reduce to:

```text
K = S0 + C * n
C = (K - S0) / n
W = K / m
K = W * m
```

### Clamping

- `C` is never negative. If `S0 * (1 + i)^n >= K`, the current savings already
  reach the target. The result is `C = 0` and a warning says no saving is needed.
- The final balance is clamped to zero within a tolerance of 0.01. This removes
  float residue from the last month.
- `W` is never negative. A non-positive capital is a validation error.

### Worked examples

| Mode | Inputs | Result |
|---|---|---|
| 1 | K = 500,000; R = 67; L = 90; r = 4% | W = **2,754.40/month** |
| 2 | W = 2,500; R = 67; L = 90; r = 4% | K = **453,818.65** |
| 3 | A = 35; R = 67; S0 = 50,000; K = 500,000; r = 5% | C = **283.25/month** |
| 4 | A = 35; R = 67; L = 90; S0 = 50,000; W = 2,500; r = 5% | K = **413,848.92**; C = **190.02/month** |
| 1 | K = 500,000; R = 67; L = 90; r = 0% | W = **1,811.59/month** |

The examples use the formulas above with full precision. The values are rounded
for display.

## Modes

The API uses one `mode` value per mode. The view shows four tabs.

### Mode 1 — Income from capital (`income_from_capital`)

**Question**: I have a capital at retirement. How much can I spend each month?

**Inputs**: `capital_at_retirement`, `retirement_age`, `life_expectancy`,
`annual_return`.

**Outputs**: `monthly_income`, the retirement schedule, the total withdrawn and the
total growth.

This is a pure retirement-phase calculation. There is no current age and no
current savings.

### Mode 2 — Capital for income (`capital_for_income`)

**Question**: I want a monthly income. How much capital do I need at retirement?

**Inputs**: `target_monthly_income`, `retirement_age`, `life_expectancy`,
`annual_return`.

**Outputs**: `capital_at_retirement`, the retirement schedule, the total withdrawn
and the total growth.

This is the inverse of mode 1. There is no current age and no current savings.

### Mode 3 — Save to capital (`save_to_capital`)

**Question**: I want a capital at retirement. How much must I save each month?

**Inputs**: `current_age`, `retirement_age`, `current_savings`,
`capital_at_retirement`, `annual_return`.

**Outputs**: `monthly_contribution`, the accumulation schedule, the total
contributed and the total growth.

The result is `0` when the current savings already reach the target.

### Mode 4 — Save to income (`save_to_income`)

**Question**: I want a monthly income in retirement. How much must I save each
month?

**Inputs**: `current_age`, `retirement_age`, `life_expectancy`, `current_savings`,
`target_monthly_income`, `annual_return`.

**Outputs**: `capital_at_retirement` (from mode 2), `monthly_contribution` (from
mode 3), the accumulation and retirement schedule, the total contributed, the
total withdrawn and the total growth.

This is the combined calculation. It runs mode 2, then mode 3.

## Schedule

`POST /retirement/simulate` returns one row per month for the chart:

```json
{
  "age": 35.0,
  "phase": "accumulation",
  "balance": 50000.0,
  "contribution": 0.0,
  "withdrawal": 0.0,
  "growth": 0.0
}
```

- Row 0 is the starting point: current age for modes 3 and 4, retirement age for
  modes 1 and 2. It has no cash flow.
- Each later row applies one month: growth on the opening balance, then the
  contribution or withdrawal.
- `phase` is `accumulation` or `retirement`.
- `age` is a decimal year, for example `35.0833` for one month after age 35.
- Modes 1 and 2 return only retirement rows. Mode 3 returns only accumulation
  rows. Mode 4 returns both.
- The final balance of the horizon is 0 within the tolerance.

## Saved scenarios

The simulation is ephemeral by default. A user can save a named scenario to load
it again. The saved scenario stores the inputs, not the results. Loading a
scenario recalculates it with the current engine.

### Data model

Table `retirement_scenarios` (migration `035_retirement_scenarios`):

```sql
CREATE TABLE retirement_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES profiles(id),
    name TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN (
        'income_from_capital', 'capital_for_income',
        'save_to_capital', 'save_to_income'
    )),
    current_age INTEGER,
    retirement_age INTEGER NOT NULL,
    life_expectancy INTEGER,
    current_savings REAL,
    capital_at_retirement REAL,
    target_monthly_income REAL,
    annual_return REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (profile_id, name)
);
```

- All numeric inputs are nullable. The service validates the fields that the
  selected mode requires.
- The table stores no currency and no results.
- Names are unique per profile.
- The table is profile-scoped. Profile deletion removes its rows.

### Rules

- A saved scenario is an input preset. The engine never reads it.
- `name` is required, trimmed, 1 to 80 characters.
- The service applies the same validation as `POST /retirement/simulate` for the
  selected mode.
- A duplicate name returns 422 with a clear message.
- Scenarios are listed by `updated_at` descending.

## API

All routes are profile-scoped (`X-Profile-ID`).

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/retirement/simulate` | Run one simulation |
| `GET` | `/retirement/scenarios` | List saved scenarios |
| `POST` | `/retirement/scenarios` | Save a new scenario |
| `PUT` | `/retirement/scenarios/{id}` | Update a saved scenario |
| `DELETE` | `/retirement/scenarios/{id}` | Delete a saved scenario |

### Simulation request

```json
{
  "mode": "save_to_income",
  "current_age": 35,
  "retirement_age": 67,
  "life_expectancy": 90,
  "current_savings": 50000,
  "capital_at_retirement": null,
  "target_monthly_income": 2500,
  "annual_return": 5.0
}
```

### Simulation response

```json
{
  "mode": "save_to_income",
  "retirement_age": 67,
  "life_expectancy": 90,
  "annual_return": 5.0,
  "capital_at_retirement": 413848.92,
  "monthly_contribution": 190.02,
  "monthly_income": 2500.0,
  "total_contributions": 72968.65,
  "total_withdrawals": 690000.0,
  "total_growth": 567031.35,
  "warnings": [],
  "schedule": []
}
```

- Fields that are not inputs or results for the mode are `null`.
- `schedule` is the monthly row list. It is omitted from this example for length.
- The totals are the sums of the schedule cash flows and growth.

### Warnings

| Code | Meaning |
|---|---|
| `savings_already_cover_target` | `C = 0` because the current savings reach the target. |
| `contribution_exceeds_income` | The required contribution is larger than the desired monthly income. The plan is valid but unusual. |

Warnings do not block the result. Validation errors do.

## View

One page, `/retirement`, under **Analysis**.

```text
Retirement                                             [EUR]

[ Income from capital ] [ Capital for income ] [ Save to capital ] [* Save to income ]

+-- Inputs --------------------+  +-- Results --------------------------+
| Current age        [35]      |  | Monthly contribution    190 EUR    |
| Retirement age     [67]      |  | Capital at 67        413,849 EUR    |
| Life expectancy    [90]      |  |                                     |
| Current savings [50,000]     |  |  Balance over age (line chart)      |
| Monthly income  [2,500]      |  |      /\                             |
| Annual return      [5.0] %   |  |   /     \                           |
|                              |  |  +-------------------------------+  |
| [Reset] [Save scenario]      |  |  Retirement - Death               |
+------------------------------+  |  Total paid in - Total withdrawn  |
                                  |  Total growth - Warnings          |
                                  +-----------------------------------+

+-- Saved scenarios ----------------------------------------------------------+
| Early retirement  Save to income  Retire 60, 3,000/month   [Load] [Delete] |
+----------------------------------------------------------------------------+
```

### Mode selector

- Four tabs, one per mode.
- Switching mode keeps the shared fields (`retirement_age`, `annual_return`) and
  hides the rest. Hidden values are kept until the page reloads.
- The results show only when every field that the current mode requires is valid.

### Inputs

- `current_age`: mode 3 and 4 only.
- `retirement_age`: all modes.
- `life_expectancy`: modes 1, 2 and 4.
- `current_savings`: modes 3 and 4.
- `capital_at_retirement`: modes 1 and 3.
- `target_monthly_income`: modes 2 and 4.
- `annual_return`: all modes, in percent.
- Number inputs use the shared `NumberInput`. Amounts are in the display currency.

### Results

- Headline metric for the mode: monthly income, required capital, or monthly
  contribution.
- Secondary metrics: capital at retirement, total contributed, total withdrawn,
  total growth.
- Balance-over-age line chart. The series splits into accumulation and retirement at the retirement age.
- Milestone rows: retirement age, life expectancy, and the end of the horizon.
- Warnings from the API. The view translates the codes.
- Privacy mode masks amounts. Ages and the annual return stay visible.

### Saved scenarios

- The list shows name, mode and key inputs. It has Load and Delete.
- **Save scenario** opens a modal with a name. If a scenario is loaded, Save
  updates it. If none is loaded, Save creates one.
- **New simulation** clears the form and the loaded scenario.
- The list is empty until the user saves the first scenario.

### Empty and error states

- No result until the mode is valid. A short hint names the missing fields.
- API validation errors appear inline under the inputs.
- A saved-scenario name that already exists shows the server message.

## Edge cases

| Case | Behaviour |
|---|---|
| `retirement_age <= current_age` in modes 3 and 4 | Rejected: the retirement age must be after the current age. |
| `life_expectancy <= retirement_age` in modes 1, 2 and 4 | Rejected: the horizon must be positive. |
| Age below 0 or above 120 | Rejected. |
| `current_savings < 0` | Rejected. |
| `capital_at_retirement <= 0` | Rejected. |
| `target_monthly_income <= 0` | Rejected. |
| `annual_return` below -20% or above 30% | Rejected. |
| 0% return | Valid. The money is saved, not invested. |
| Current savings already reach the target | `C = 0`, warning `savings_already_cover_target`. |
| Contribution larger than the desired income | Result is valid, warning `contribution_exceeds_income`. |
| Very long horizon | Accepted up to age 120. The schedule can be long; the chart uses yearly points. |
| Privacy mode | Amounts masked; ages and rates visible. |
| Display currency changes | The page relabels the amounts. Saved scenarios store numbers, not a currency. |

## Test plan

**Backend**

- Mode 1: known capital, rate and horizon gives the expected monthly income.
- Mode 2: expected capital equals the inverse of mode 1.
- Mode 3: expected contribution equals the annuity formula; 0% case.
- Mode 4: required capital and contribution match the two-step result.
- Current savings above the target gives `C = 0` and the warning.
- Invalid ages, negative amounts and out-of-range returns return 422.
- Scenario CRUD: create, list, update, duplicate name, delete, profile isolation.
- Migration: the table, the unique key and the delete order are present.

**Frontend**

- Mode tabs show the correct fields.
- A valid mode calls `POST /retirement/simulate` and renders the headline, chart
  and milestones.
- Privacy mode masks the amounts.
- Save, load and delete a scenario.
- Empty state and API error state.
- i18n keys exist in EN, ES and JA.

**E2E**

- `/retirement` loads and shows the page title.

## Delivery

1. Docs: this plan, UC-59 to UC-63, the view spec, the calculation section and the
   index updates.
2. Backend: migration, models, service, routes and tests.
3. Frontend: API client, page, components, i18n, sidebar and tests.
4. Versions: BE `0.38.0`, FE `0.44.0`. One changelog entry per service.

## Future extensions

- Separate accumulation and retirement returns.
- An inflation input with nominal and real display.
- A pension or other monthly retirement income.
- An inheritance target at the end of the horizon.
- Monte Carlo simulation and historical return sequences.
- Side-by-side scenario comparison.
- A dashboard card with the current plan and a funded ratio.

## Decisions log

1. **Real return, today's money.** No inflation field. The return is above
   inflation. This keeps the form short and the long-horizon numbers honest.
2. **One annual return.** The same rate applies before and after retirement.
3. **Monthly, end-of-month cash flows.** Ordinary annuity. The convention is
   documented in §18 of the calculation reference.
4. **Ephemeral by default, named scenarios optional.** The database stores inputs
   only. Results are always recomputed.
5. **No stored currency.** Saved scenario amounts are in the display currency at
   load time. The page relabels when the display currency changes.
6. **Sidebar under Analysis.** Retirement is a forward-looking analysis next to
   Cash Flow, Tax and Investment Market Cycle.
7. **Backend owns the math.** The engine is pure and tested. The frontend formats
   the result.
8. **No comparison in v1.** Saved scenarios are presets, not a comparison table.
