import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { setNumberFormat } from '$lib/preferences/numberFormat.svelte';
import Page from '../../routes/screener/+page.svelte';

const { screenerMock } = vi.hoisted(() => ({
  screenerMock: {
    list: vi.fn(),
    detail: vi.fn(),
    sync: vi.fn(),
  },
}));

vi.mock('$lib/api/screener.js', () => ({ screenerApi: screenerMock }));

const YEARS = ['2022-09-30', '2023-09-30', '2024-09-30', '2025-09-30'];

const LIST = {
  as_of: '2026-12-01T12:00:00+00:00',
  counts: { total: 2, stocks: 1, analysed: 1, stale: 0 },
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
      fair_value: 142.5,
      margin_of_safety_pct: 15.79,
      pe: 24,
      roe_pct: 21,
      checklist_score: 7,
      checklist_max: 8,
      checklist_verdict: 'strong',
      trend: 'growing',
    },
    {
      market_code: 'VOO',
      ticker: 'VOO',
      name: 'Vanguard S&P 500',
      asset_type: 'ETF',
      currency: 'USD',
      held: false,
      price: 400,
      price_as_of: '2026-12-01',
      price_source: 'market-api',
      has_fundamentals: false,
      fetched_at: null,
      stale: false,
      fair_value: null,
      margin_of_safety_pct: null,
      pe: null,
      roe_pct: null,
      checklist_score: null,
      checklist_max: null,
      checklist_verdict: null,
      trend: null,
    },
  ],
};

const DETAIL = {
  ...LIST.items[0],
  long_name: 'Apple Inc.',
  sector: 'Technology',
  industry: 'Consumer Electronics',
  fair_value_eps: 5,
  fair_value_growth_pct: 10,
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
    { key: 'margin_of_safety', value: 15.79, secondary: null, threshold: 25, unit: 'pct', passed: false, available: true },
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

describe('Market screener page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setLocale('en-US');
    setNumberFormat('dot-comma');
    screenerMock.list.mockResolvedValue(LIST);
    screenerMock.detail.mockResolvedValue(DETAIL);
    screenerMock.sync.mockResolvedValue({ synced: 1, skipped: 1, errors: [], busy: false, circuit_open: false });
  });

  afterEach(cleanup);

  it('renders the watchlist, summary and analysis', async () => {
    render(Page);

    await screen.findByText('AAPL');
    expect(screen.getByText('Market assets')).toBeTruthy();
    expect(screen.getByText('Analysed')).toBeTruthy();
    expect(screen.getAllByText('Strong').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Growing').length).toBeGreaterThan(0);
    expect(screen.getByText('7/8')).toBeTruthy();
    expect(screen.getAllByText('Not analysed').length).toBeGreaterThan(0);
  });

  it('filters the list', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByLabelText('Held only'));
    expect(screen.queryByText('Vanguard S&P 500')).toBeNull();
    expect(screen.getByText('Apple Inc.')).toBeTruthy();

    await fireEvent.click(screen.getByLabelText('Held only'));
    await fireEvent.click(screen.getByLabelText('Analysed only'));
    expect(screen.queryByText('Vanguard S&P 500')).toBeNull();
  });

  it('opens the stock analysis modal with trends', async () => {
    render(Page);
    await fireEvent.click(await screen.findByText('AAPL'));

    await waitFor(() => expect(screenerMock.detail).toHaveBeenCalledWith('AAPL'));
    expect(await screen.findByText('Buffett-style checklist')).toBeTruthy();
    expect(screen.getByText('Five-year trends')).toBeTruthy();
    expect(screen.getAllByText('Revenue').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Growing').length).toBeGreaterThan(0);
    expect(screen.getByText(/Score 7 \/ 8/)).toBeTruthy();
  });

  it('refreshes fundamentals and reloads the list', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Refresh fundamentals' }));

    await waitFor(() => expect(screenerMock.sync).toHaveBeenCalledWith({ maxAgeHours: 168 }));
    await waitFor(() => expect(screenerMock.list).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(/1 updated · 1 fresh · 0 failed/)).toBeTruthy();
  });
});
