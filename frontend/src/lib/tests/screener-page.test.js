import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { setNumberFormat } from '$lib/preferences/numberFormat.svelte';
import Page from '../../routes/screener/+page.svelte';

const { screenerMock } = vi.hoisted(() => ({
  screenerMock: {
    universes: vi.fn(),
    rows: vi.fn(),
    detail: vi.fn(),
    importSymbols: vi.fn(),
    removeUniverse: vi.fn(),
    startSync: vi.fn(),
    status: vi.fn(),
  },
}));

vi.mock('$lib/api/screener.js', () => ({ screenerApi: screenerMock }));

const UNIVERSES = [
  { universe: 'S&P 500', total: 3, synced: 3, status: 'done', done: 3, failed: 0 },
];

const ROWS = {
  universe: 'S&P 500',
  as_of: '2026-12-01T12:00:00+00:00',
  total: 3,
  synced: 3,
  rows: [
    {
      market_code: 'AAPL',
      name: 'Apple Inc.',
      sector: 'Technology',
      currency: 'USD',
      price: 200,
      price_growth_1y_pct: 20,
      pe: 30,
      roe_pct: 25,
      debt_to_equity_pct: 40,
      revenue_growth_pct: 8,
      operating_margin_pct: 30,
      peg: 2.5,
      recommendation: 'buy',
      overall_risk: 2,
      target_upside_pct: 15,
      margin_of_safety_pct: 20,
      fetched_at: '2026-12-01T12:00:00+00:00',
    },
    {
      market_code: 'MSFT',
      name: 'Microsoft Corp.',
      sector: 'Technology',
      currency: 'USD',
      price: 400,
      price_growth_1y_pct: -5,
      pe: 35,
      roe_pct: 30,
      debt_to_equity_pct: 60,
      revenue_growth_pct: 12,
      operating_margin_pct: 40,
      peg: 2.1,
      recommendation: 'hold',
      overall_risk: 6,
      target_upside_pct: 5,
      margin_of_safety_pct: -10,
      fetched_at: '2026-12-01T12:00:00+00:00',
    },
    {
      market_code: 'JPM',
      name: 'JPMorgan Chase',
      sector: 'Financials',
      currency: 'USD',
      price: 150,
      price_growth_1y_pct: 10,
      pe: 12,
      roe_pct: 15,
      debt_to_equity_pct: 120,
      revenue_growth_pct: 6,
      operating_margin_pct: 35,
      peg: 1.2,
      recommendation: 'sell',
      overall_risk: 3,
      target_upside_pct: -2,
      margin_of_safety_pct: 25,
      fetched_at: '2026-12-01T12:00:00+00:00',
    },
  ],
};

const DETAIL = {
  market_code: 'AAPL',
  ticker: 'AAPL',
  name: 'Apple Inc.',
  asset_type: 'STOCK',
  currency: 'USD',
  price: 200,
  fair_value: 250,
  margin_of_safety_pct: 20,
  pe: 30,
  roe_pct: 25,
  checklist_score: 7,
  checklist_max: 8,
  checklist_verdict: 'strong',
  trend: 'growing',
  has_fundamentals: true,
  sector: 'Technology',
  industry: 'Consumer Electronics',
  long_name: 'Apple Inc.',
  fundamentals: null,
  criteria: [],
  trends: null,
  fair_value_warnings: [],
};

describe('Screener page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    setLocale('en-US');
    setNumberFormat('dot-comma');
    screenerMock.universes.mockResolvedValue(UNIVERSES);
    screenerMock.rows.mockResolvedValue(ROWS);
    screenerMock.status.mockResolvedValue(UNIVERSES[0]);
    screenerMock.detail.mockResolvedValue(DETAIL);
    screenerMock.importSymbols.mockResolvedValue({ universe: 'S&P 500', added: 1, removed: 0, total: 4 });
    screenerMock.startSync.mockResolvedValue({ ...UNIVERSES[0], running: true });
  });

  afterEach(cleanup);

  it('renders the universe rows and the clustered bands', async () => {
    const { container } = render(Page);

    expect(await screen.findByText('AAPL')).toBeTruthy();
    expect(screen.getByText('MSFT')).toBeTruthy();
    expect(screen.getByText('JPM')).toBeTruthy();
    expect(screen.getByText('3 of 3 rows')).toBeTruthy();
    expect(container.querySelector('.band-green')).toBeTruthy();
  });

  it('renders the universe block and the new column labels', async () => {
    render(Page);
    await screen.findByText('AAPL');

    expect(screen.getByRole('heading', { name: 'S&P 500' })).toBeTruthy();
    expect(screen.getByText('Switch universe')).toBeTruthy();
    expect(screen.getByText('Stock price 1y')).toBeTruthy();
    expect(screen.getByText('Revenue')).toBeTruthy();

    const headers = screen.getAllByRole('columnheader');
    expect(headers[0].textContent).toContain('Ticker / Name');
    expect(headers[1].textContent).toContain('Sector');
  });

  it('quick-adds a ticker to the current universe', async () => {
    screenerMock.importSymbols.mockResolvedValue({ universe: 'S&P 500', added: 1, removed: 0, total: 4 });
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: 'nvda' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(screenerMock.importSymbols).toHaveBeenCalledWith('S&P 500', 'NVDA', false));
    await waitFor(() => expect(screenerMock.startSync).toHaveBeenCalledWith('S&P 500'));
  });

  it('explains an existing ticker instead of adding it twice', async () => {
    screenerMock.importSymbols.mockResolvedValue({ universe: 'S&P 500', added: 0, removed: 0, total: 3 });
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: 'AAPL' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Already in this universe.')).toBeTruthy();
  });

  it('rejects an invalid ticker without calling the API', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: '!!!' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Not a valid ticker.')).toBeTruthy();
    expect(screenerMock.importSymbols).not.toHaveBeenCalled();
  });

  it('filters the rows by text', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByPlaceholderText('Search ticker, name or sector'), {
      target: { value: 'JPM' },
    });

    expect(screen.getByText('JPM')).toBeTruthy();
    expect(screen.queryByText('AAPL')).toBeNull();
    expect(screen.getByText('1 of 3 rows')).toBeTruthy();
  });

  it('opens the analysis modal for a row', async () => {
    render(Page);
    await fireEvent.click(await screen.findByText('AAPL'));

    await waitFor(() => expect(screenerMock.detail).toHaveBeenCalledWith('S&P 500', 'AAPL'));
    expect(await screen.findByText('Buffett-style checklist')).toBeTruthy();
  });

  it('imports a ticker list', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Import tickers' }));
    await fireEvent.input(screen.getByPlaceholderText('S&P 500'), { target: { value: 'S&P 500' } });
    await fireEvent.input(screen.getByPlaceholderText(/AAPL/), {
      target: { value: 'NVDA' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Import' }));

    await waitFor(() => expect(screenerMock.importSymbols).toHaveBeenCalledWith('S&P 500', 'NVDA', false));
  });

  it('shows the empty state when there are no universes', async () => {
    screenerMock.universes.mockResolvedValue([]);

    render(Page);

    expect(await screen.findByText('No universes yet')).toBeTruthy();
  });
});
