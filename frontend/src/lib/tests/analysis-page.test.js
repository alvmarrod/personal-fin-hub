import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { setNumberFormat } from '$lib/preferences/numberFormat.svelte';
import Page from '../../routes/asset-analysis/+page.svelte';

const { analysisMock } = vi.hoisted(() => ({
  analysisMock: {
    list: vi.fn(),
    detail: vi.fn(),
    sync: vi.fn(),
  },
}));

vi.mock('$lib/api/analysis.js', () => ({ analysisApi: analysisMock }));

const YEARS = ['2022-09-30', '2023-09-30', '2024-09-30', '2025-09-30'];

const LIST = {
  as_of: '2026-12-01T12:00:00+00:00',
  counts: { total: 2, stocks: 2, analysed: 2, stale: 0 },
  items: [
    {
      market_code: 'AAPL',
      ticker: 'AAPL',
      name: 'Apple Inc.',
      asset_type: 'STOCK',
      currency: 'USD',
      held: true,
      price: 120,
      price_as_of: '2026-12-01',
      price_source: 'market-api',
      has_fundamentals: true,
      fetched_at: '2026-12-01T12:00:00+00:00',
      stale: false,
      fair_value: 192.5,
      margin_of_safety_pct: 37.66,
      fair_value_flagged: false,
      pe: 24,
      roe_pct: 21,
      checklist_score: 8,
      checklist_max: 8,
      checklist_verdict: 'strong',
      trend: 'growing',
    },
    {
      market_code: 'MSFT',
      ticker: 'MSFT',
      name: 'Microsoft',
      asset_type: 'STOCK',
      currency: 'USD',
      held: false,
      price: 420,
      price_as_of: '2026-12-01',
      price_source: 'market-api',
      has_fundamentals: true,
      fetched_at: '2026-12-01T12:00:00+00:00',
      stale: false,
      fair_value: 450,
      margin_of_safety_pct: 6.67,
      pe: 35,
      roe_pct: 30,
      checklist_score: 4,
      checklist_max: 8,
      checklist_verdict: 'fair',
      trend: 'mixed',
    },
  ],
};

const DETAIL = {
  ...LIST.items[0],
  long_name: 'Apple Inc.',
  sector: 'Technology',
  industry: 'Consumer Electronics',
  fair_value_eps: 5,
  fair_value_growth_pct: 15.016,
  fair_value_eps_source: 'trailing_eps',
  fair_value_growth_source: '5y_net_income_cagr',
  fair_value_growth_raw_pct: 15.016,
  fair_value_warnings: [],
  fundamentals: {
    market_cap: 30_000_000_000,
    pe: 24,
    forward_pe: 18,
    pb: 4.8,
    roe_pct: 21,
    roic_pct: 15,
    debt_to_equity_pct: 30,
    profit_margin_pct: 12,
    revenue_growth_pct: 8,
    earnings_growth_pct: 10,
    free_cashflow: 5_000_000_000,
    dividend_yield_pct: 1,
    payout_ratio_pct: 24,
    beta: 1.1,
    week52_low: 100,
    week52_high: 130,
    analyst_target: 135,
    target_upside_pct: 12.5,
    recommendation: 'buy',
  },
  criteria: [
    { key: 'roe', value: 21, secondary: null, threshold: 15, unit: 'pct', passed: true, available: true },
    { key: 'roic', value: 15, secondary: null, threshold: 12, unit: 'pct', passed: true, available: true },
    { key: 'debt_to_equity', value: 30, secondary: null, threshold: 50, unit: 'pct', passed: true, available: true },
    { key: 'profit_margin', value: 12, secondary: null, threshold: 10, unit: 'pct', passed: true, available: true },
    { key: 'free_cashflow', value: 5_000_000_000, secondary: null, threshold: 0, unit: 'amount', passed: true, available: true },
    { key: 'growth', value: 8, secondary: 10, threshold: 0, unit: 'pct', passed: true, available: true },
    { key: 'margin_of_safety', value: 37.66, secondary: null, threshold: 25, unit: 'pct', passed: true, available: true },
    { key: 'forward_pe', value: 18, secondary: null, threshold: 20, unit: 'ratio', passed: true, available: true },
  ],
  trends: {
    years: YEARS,
    metrics: {
      revenue: { values: [100, 112, 126, 139], change_pct: 11.6, change_pp: null, verdict: 'growing', unit: 'amount' },
      net_income: { values: [12, 14, 15, 18], change_pct: 14.5, change_pp: null, verdict: 'growing', unit: 'amount' },
      free_cashflow: { values: [9, 11, 12, 15], change_pct: 18.6, change_pp: null, verdict: 'growing', unit: 'amount' },
      net_margin: { values: [12, 12.5, 11.9, 12.9], change_pct: null, change_pp: 0.9, verdict: 'stable', unit: 'pct' },
      roe: { values: [18, 19, 18.5, 20], change_pct: null, change_pp: 2, verdict: 'improving', unit: 'pct' },
    },
    overall: 'growing',
  },
};

describe('Asset analysis page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setLocale('en-US');
    setNumberFormat('dot-comma');
    analysisMock.list.mockResolvedValue(LIST);
    analysisMock.detail.mockResolvedValue(DETAIL);
    analysisMock.sync.mockResolvedValue({ synced: 1, skipped: 1, errors: [], busy: false, circuit_open: false });
  });

  afterEach(cleanup);

  it('renders the stock watchlist, summary and trend badges', async () => {
    render(Page);

    await screen.findByText('AAPL');
    expect(screen.getByText('Stocks')).toBeTruthy();
    expect(screen.getByText('Analysed')).toBeTruthy();
    expect(screen.getAllByText('Strong').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Growing').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Mixed').length).toBeGreaterThan(0);
    expect(screen.getByText('8/8')).toBeTruthy();
    expect(screen.getByText('4/8')).toBeTruthy();
    expect(screen.queryByText('Type')).toBeNull();
    expect(screen.queryByText('Held')).toBeNull();
    expect(screen.queryByPlaceholderText('Search ticker or name')).toBeNull();
    expect(screen.queryByLabelText('Held only')).toBeNull();
  });

  it('opens the stock analysis modal with trends', async () => {
    render(Page);
    await fireEvent.click(await screen.findByText('AAPL'));

    await waitFor(() => expect(analysisMock.detail).toHaveBeenCalledWith('AAPL'));
    expect(await screen.findByText('Buffett-style checklist')).toBeTruthy();
    expect(screen.getByText('Five-year trends')).toBeTruthy();
    expect(screen.getAllByText('Revenue').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Growing').length).toBeGreaterThan(0);
    expect(screen.getByText(/Score 8 \/ 8/)).toBeTruthy();
  });

  it('shows the fair value warning and the table marker', async () => {
    const flagged = { ...LIST.items[0], fair_value_flagged: true };
    analysisMock.list.mockResolvedValue({ ...LIST, items: [flagged, LIST.items[1]] });
    analysisMock.detail.mockResolvedValue({
      ...DETAIL,
      fair_value_flagged: true,
      fair_value_warnings: ['fair_value_outlier'],
    });

    const { container } = render(Page);
    await screen.findByText('AAPL');

    expect(container.querySelector('.fair-warning-mark')).toBeTruthy();
    await fireEvent.click(screen.getByText('AAPL'));
    expect(await screen.findByText(/outlier/i)).toBeTruthy();
  });

  it('explains a non-positive growth input', async () => {
    analysisMock.detail.mockResolvedValue({
      ...DETAIL,
      fair_value: null,
      margin_of_safety_pct: null,
      fair_value_eps: 385.3,
      fair_value_growth_pct: null,
      fair_value_growth_source: '5y_net_income_cagr',
      fair_value_growth_raw_pct: -2.93,
      fair_value_warnings: ['growth_non_positive'],
      criteria: DETAIL.criteria.map((criterion) =>
        criterion.key === 'margin_of_safety'
          ? { ...criterion, value: null, passed: null, available: false }
          : criterion
      ),
    });

    render(Page);
    await fireEvent.click(await screen.findByText('AAPL'));

    expect(await screen.findByText(/positive growth rate is required/i)).toBeTruthy();
    expect(screen.getByText('Raw growth')).toBeTruthy();
    expect(screen.getByText('-2.9%')).toBeTruthy();
  });

  it('refreshes fundamentals and reloads the list', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Refresh fundamentals' }));

    await waitFor(() => expect(analysisMock.sync).toHaveBeenCalledWith({ maxAgeHours: 168 }));
    await waitFor(() => expect(analysisMock.list).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(/1 updated · 1 fresh · 0 failed/)).toBeTruthy();
  });
});
