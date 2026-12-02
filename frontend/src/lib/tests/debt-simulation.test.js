import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, cleanup, waitFor } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { privacyHidden, togglePrivacy } from '$lib/preferences/privacy.svelte';
import { formatDate } from '$lib/utils/format.svelte';
import DebtSimulation from '../components/modals/DebtSimulation.svelte';

const { simulateMock } = vi.hoisted(() => ({ simulateMock: vi.fn() }));

vi.mock('$lib/api/debt.js', () => ({ debtApi: { simulate: simulateMock } }));

const ROWS = Array.from({ length: 12 }, (_, index) => ({
  due_date: `2026-${String(index + 1).padStart(2, '0')}-01`,
  payment_amount: 110,
  principal_amount: 100,
  interest_amount: 10,
  balance: 1200 - (index + 1) * 100,
}));

const PROPS = {
  principal: '1200',
  annualRate: '10',
  startDate: '2026-01-01',
  termMonths: '12',
  installmentMode: 'equal_payment',
  dayCount: 'monthly',
  rateResetMode: 'recalculate_installment',
  currency: 'EUR',
};

describe('Debt simulation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setLocale('en-US');
    simulateMock.mockResolvedValue(ROWS);
  });

  afterEach(() => {
    cleanup();
    if (privacyHidden()) togglePrivacy();
  });

  it('renders the chart and the predictions', async () => {
    const { container } = render(DebtSimulation, { props: PROPS });

    await waitFor(() => expect(simulateMock).toHaveBeenCalled(), { timeout: 1500 });
    expect(await screen.findByText('After 1 year')).toBeTruthy();
    expect(screen.getByText('50% principal paid')).toBeTruthy();
    expect(screen.getByText('100% principal paid')).toBeTruthy();
    expect(screen.getByText(new RegExp(formatDate('2026-06-01')))).toBeTruthy();
    expect(screen.getByText(new RegExp(formatDate('2026-12-01')))).toBeTruthy();
    expect(container.querySelector('canvas')).toBeTruthy();
    expect(simulateMock).toHaveBeenCalledWith(
      expect.objectContaining({ principal: 1200, installment_mode: 'equal_payment' }),
    );
  });

  it('masks the amounts in privacy mode', async () => {
    togglePrivacy();
    render(DebtSimulation, { props: PROPS });

    await waitFor(() => expect(simulateMock).toHaveBeenCalled(), { timeout: 1500 });
    await screen.findByText('After 1 year');
    expect(screen.getAllByText(/\*{8}EUR/).length).toBeGreaterThan(0);
  });

  it('waits for the required terms', () => {
    render(DebtSimulation, { props: { ...PROPS, principal: '' } });

    expect(screen.getByText('Complete the debt terms to see the simulation.')).toBeTruthy();
    expect(simulateMock).not.toHaveBeenCalled();
  });
});
