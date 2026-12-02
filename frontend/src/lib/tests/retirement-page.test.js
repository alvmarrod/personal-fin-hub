import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { setNumberFormat } from '$lib/preferences/numberFormat.svelte';
import Page from '../../routes/retirement/+page.svelte';

const { retirementMock } = vi.hoisted(() => ({
  retirementMock: {
    simulate: vi.fn(),
    scenarios: vi.fn(),
    createScenario: vi.fn(),
    updateScenario: vi.fn(),
    removeScenario: vi.fn(),
  },
}));

vi.mock('$lib/api/retirement.js', () => ({ retirementApi: retirementMock }));

const RESULT = {
  mode: 'save_to_income',
  retirement_age: 67,
  life_expectancy: 90,
  annual_return: 5,
  capital_at_retirement: 413848.92,
  monthly_contribution: 190.02,
  monthly_income: 2500,
  total_contributions: 72968.65,
  total_withdrawals: 690000,
  total_growth: 567031.35,
  warnings: [],
  schedule: [
    { age: 35, phase: 'accumulation', balance: 50000, contribution: 0, withdrawal: 0, growth: 0 },
    { age: 35.0833, phase: 'accumulation', balance: 50191.42, contribution: 190.02, withdrawal: 0, growth: 1.4 },
    { age: 67, phase: 'accumulation', balance: 413848.92, contribution: 190.02, withdrawal: 0, growth: 1000 },
    { age: 67.0833, phase: 'retirement', balance: 412000, contribution: 0, withdrawal: 2500, growth: 1685 },
    { age: 90, phase: 'retirement', balance: 0, contribution: 0, withdrawal: 2500, growth: 10 },
  ],
};

const SCENARIO = {
  id: 3,
  name: 'Early',
  mode: 'save_to_capital',
  current_age: 40,
  retirement_age: 60,
  life_expectancy: null,
  current_savings: 10000,
  capital_at_retirement: 300000,
  target_monthly_income: null,
  annual_return: 4,
  created_at: '2026-12-02T10:00:00',
  updated_at: '2026-12-02T10:00:00',
};

describe('Retirement page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setLocale('en-US');
    setNumberFormat('dot-comma');
    retirementMock.simulate.mockResolvedValue(RESULT);
    retirementMock.scenarios.mockResolvedValue([]);
    retirementMock.removeScenario.mockResolvedValue(null);
  });

  afterEach(cleanup);

  async function fillSaveToIncome() {
    await fireEvent.input(screen.getByLabelText('Current age'), { target: { value: '35' } });
    await fireEvent.input(screen.getByLabelText('Retirement age'), { target: { value: '67' } });
    await fireEvent.input(screen.getByLabelText('Life expectancy (age at death)'), { target: { value: '90' } });
    await fireEvent.input(screen.getByLabelText('Current savings'), { target: { value: '50000' } });
    await fireEvent.input(screen.getByLabelText('Monthly income'), { target: { value: '2500' } });
  }

  it('calculates the save-to-income simulation', async () => {
    const { container } = render(Page);
    await fillSaveToIncome();

    await waitFor(() => expect(retirementMock.simulate).toHaveBeenCalled(), { timeout: 1500 });
    expect(await screen.findByText('Monthly contribution')).toBeTruthy();
    expect(screen.getByText(/190,02/)).toBeTruthy();
    expect(container.querySelector('canvas')).toBeTruthy();
    expect(retirementMock.simulate).toHaveBeenLastCalledWith(
      expect.objectContaining({ mode: 'save_to_income', current_age: 35, target_monthly_income: 2500 }),
    );
  });

  it('switches the fields with the mode', async () => {
    render(Page);

    await fireEvent.click(screen.getByRole('button', { name: 'Income from capital' }));

    expect(screen.getByLabelText('Capital at retirement')).toBeTruthy();
    expect(screen.queryByLabelText('Current age')).toBeNull();
  });

  it('saves the current simulation as a scenario', async () => {
    retirementMock.createScenario.mockResolvedValue({ ...SCENARIO, id: 7, name: 'Mine', mode: 'save_to_income' });
    render(Page);
    await fillSaveToIncome();
    await waitFor(() => expect(retirementMock.simulate).toHaveBeenCalled(), { timeout: 1500 });

    await fireEvent.click(screen.getByRole('button', { name: 'Save scenario' }));
    await fireEvent.input(screen.getByLabelText('Scenario name'), { target: { value: 'Mine' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(retirementMock.createScenario).toHaveBeenCalled());
    expect(retirementMock.createScenario).toHaveBeenCalledWith(
      expect.objectContaining({ name: 'Mine', mode: 'save_to_income', current_age: 35 }),
    );
  });

  it('loads and deletes a saved scenario', async () => {
    retirementMock.scenarios.mockResolvedValue([SCENARIO]);
    render(Page);
    await screen.findByText('Early');

    await fireEvent.click(screen.getByRole('button', { name: 'Load' }));
    expect(screen.getByLabelText('Retirement age').value).toBe('60');
    expect(screen.getByLabelText('Current age').value).toBe('40');

    await fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    const dialog = await screen.findByRole('dialog');
    await fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));

    await waitFor(() => expect(retirementMock.removeScenario).toHaveBeenCalledWith(3));
  });
});
