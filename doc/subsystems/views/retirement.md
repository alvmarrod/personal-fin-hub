# View: Retirement (`/retirement`)

**Status**: implemented (BE 0.38.0 / FE 0.44.0).
**Source** (planned): `frontend/src/routes/retirement/+page.svelte`,
`lib/components/retirement/*`.

Design record: `doc/plans/retirement.md`. UC-59 to UC-63.

## Layout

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

Below 900px the inputs and results stack in one column, inputs first. The saved
scenarios card stays below both.

## Data

- `POST /retirement/simulate` — mode and inputs. The response has the headline
  values, the monthly schedule, the totals and the warnings.
- `GET /retirement/scenarios` — saved scenarios.
- `POST /retirement/scenarios` — save the current inputs.
- `PUT /retirement/scenarios/{id}` — update a saved scenario.
- `DELETE /retirement/scenarios/{id}` — delete a saved scenario.
- The page follows the global display currency. There is no page currency
  selector and no FX conversion.

## Modes

| Tab | Mode key | Inputs |
|---|---|---|
| Income from capital | `income_from_capital` | retirement age, capital at retirement, life expectancy, return |
| Capital for income | `capital_for_income` | retirement age, desired monthly income, life expectancy, return |
| Save to capital | `save_to_capital` | current age, retirement age, current savings, target capital, return |
| Save to income | `save_to_income` | current age, retirement age, life expectancy, current savings, desired monthly income, return |

Switching tabs keeps the shared fields (`retirement_age`, `annual_return`). Hidden
fields keep their values until the page reloads. The result appears only when the
current mode is valid.

## Results

- **Headline metric**: monthly income, required capital, or monthly contribution,
  depending on the mode.
- **Secondary metrics**: capital at retirement, total contributed, total
  withdrawn, total growth.
- **Balance chart**: line chart with age on the x-axis and the balance on the y.
  The series splits into accumulation and retirement at the retirement age. Modes 1 and 2 show the retirement
  phase only. Mode 3 shows the accumulation phase only. Mode 4 shows both.
- **Milestones**: retirement age, life expectancy, and the end of the horizon.
- **Warnings**: translated from the API warning codes.
- **Privacy mode**: amounts are masked. Ages and the annual return stay visible.

## Behaviour

- **Live calculation**: inputs are sent with a 350 ms debounce. A stale response
  is ignored. There is no Calculate button.
- **Reset**: clears the inputs, the result and the loaded scenario.
- **Save scenario**: opens a modal with a name. If a scenario is loaded, Save
  updates it; otherwise Save creates one. A duplicate name shows the server
  message.
- **Load scenario**: fills the form, marks the scenario as loaded, and runs the
  simulation.
- **Delete scenario**: asks for confirmation.
- **Saved scenario card**: shows name, mode and key inputs. It lists by last
  update, newest first.
- **Empty saved list**: a short line says that the user can save the current
  simulation.
- **Validation errors**: shown inline in the results area. The result clears until a
  valid request succeeds.

## Edge cases

| Case | Behaviour |
|---|---|
| Incomplete fields for the current mode | No request; hint names the missing fields. |
| Retirement age not after current age (modes 3/4) | Inline error; no request. |
| Life expectancy not after retirement age (modes 1/2/4) | Inline error; no request. |
| Age outside 0 to 120 | Inline error; no request. |
| Negative current savings, non-positive target | Inline error; no request. |
| Current savings already reach the target | Result shows a 0 contribution and the no-saving warning. |
| Contribution larger than the desired income | Result is shown with a warning. |
| Privacy mode | Amounts masked; ages and rates visible. |
| Display currency changes | Amounts are relabelled. Saved scenarios store numbers only. |
| No saved scenarios | Empty list with a save hint. |

## Out of scope

- Taxes, fees, pensions and social security.
- Inflation and nominal values.
- Separate accumulation and retirement returns.
- Monte Carlo and historical return sequences.
- Inheritance target.
- Side-by-side scenario comparison.
- Dashboard card.
