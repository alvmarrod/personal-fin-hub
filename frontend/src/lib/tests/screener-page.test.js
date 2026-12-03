import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/svelte';
import { setLocale } from '$lib/i18n/index.svelte';
import { setNumberFormat } from '$lib/preferences/numberFormat.svelte';
import Page from '../../routes/screener/+page.svelte';
import { SCREENER_STATE_VERSION } from '$lib/utils/screening.js';

const { screenerMock } = vi.hoisted(() => ({
  screenerMock: {
    lists: vi.fn(),
    createList: vi.fn(),
    renameList: vi.fn(),
    deleteList: vi.fn(),
    symbols: vi.fn(),
    addSymbols: vi.fn(),
    removeSymbol: vi.fn(),
    removeSymbols: vi.fn(),
    rows: vi.fn(),
    detail: vi.fn(),
    startSync: vi.fn(),
    status: vi.fn(),
  },
}));

vi.mock('$lib/api/screener.js', () => ({ screenerApi: screenerMock }));

const LISTS = [
  { id: 1, name: 'S&P 500', total: 3, synced: 3, status: 'done', done: 3, failed: 0 },
];

function criteria(roePass) {
  return [
    { key: 'roe', value: 20, secondary: null, threshold: 15, unit: 'pct', passed: roePass, available: true },
    { key: 'roic', value: 15, secondary: null, threshold: 12, unit: 'pct', passed: true, available: true },
    { key: 'debt_to_equity', value: 40, secondary: null, threshold: 50, unit: 'pct', passed: true, available: true },
    { key: 'profit_margin', value: 12, secondary: null, threshold: 10, unit: 'pct', passed: true, available: true },
    { key: 'free_cashflow', value: 1000, secondary: null, threshold: 0, unit: 'amount', passed: true, available: true },
    { key: 'growth', value: 8, secondary: 10, threshold: 0, unit: 'pct', passed: true, available: true },
    { key: 'margin_of_safety', value: 20, secondary: null, threshold: 25, unit: 'pct', passed: true, available: true },
    { key: 'forward_pe', value: 18, secondary: null, threshold: 20, unit: 'ratio', passed: true, available: true },
  ];
}

const ROWS = {
  list_id: 1,
  list_name: 'S&P 500',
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
      checklist_score: 8,
      checklist_max: 8,
      checklist_verdict: 'strong',
      trend: 'growing',
      criteria: criteria(true),
      trend_metrics: {
        revenue: 'growing',
        net_income: 'growing',
        free_cashflow: 'growing',
        net_margin: 'stable',
        roe: 'improving',
      },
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
      checklist_score: 7,
      checklist_max: 8,
      checklist_verdict: 'good',
      trend: 'mixed',
      criteria: criteria(true),
      trend_metrics: {
        revenue: 'growing',
        net_income: 'growing',
        free_cashflow: 'stable',
        net_margin: 'stable',
        roe: 'improving',
      },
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
      checklist_score: 7,
      checklist_max: 8,
      checklist_verdict: 'good',
      trend: 'stable',
      criteria: criteria(false),
      trend_metrics: {
        revenue: 'stable',
        net_income: 'mixed',
        free_cashflow: 'declining',
        net_margin: 'stable',
        roe: 'stable',
      },
      fetched_at: '2026-12-01T12:00:00+00:00',
    },
  ],
};
const SYMBOLS = {
  list_id: 1,
  symbols: [
    { symbol: 'AAPL', name: 'Apple Inc.', sector: 'Technology', fetched_at: '2026-12-01T12:00:00+00:00', stale: false, has_analysis: true },
    { symbol: 'MSFT', name: 'Microsoft Corp.', sector: 'Technology', fetched_at: '2026-12-01T12:00:00+00:00', stale: false, has_analysis: true },
    { symbol: 'JPM', name: 'JPMorgan Chase', sector: 'Financials', fetched_at: '2026-12-01T12:00:00+00:00', stale: false, has_analysis: true },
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
  checklist_score: 8,
  checklist_max: 8,
  checklist_verdict: 'strong',
  trend: 'growing',
  has_fundamentals: true,
  sector: 'Technology',
  industry: 'Consumer Electronics',
  long_name: 'Apple Inc.',
  fundamentals: null,
  criteria: criteria(true),
  trends: {
    years: ['2021-09-30', '2022-09-30', '2023-09-30', '2024-09-30', '2025-09-30'],
    metrics: {
      revenue: { values: [100, 112, 126, 139, 154], change_pct: 11.4, change_pp: null, verdict: 'growing', unit: 'amount' },
      net_income: { values: [12, 14, 15, 18, 21], change_pct: 15.0, change_pp: null, verdict: 'growing', unit: 'amount' },
      free_cashflow: { values: [9, 11, 12, 15, 18], change_pct: 18.0, change_pp: null, verdict: 'growing', unit: 'amount' },
      net_margin: { values: [12, 12.5, 11.9, 12.9, 13.6], change_pct: null, change_pp: 1.6, verdict: 'stable', unit: 'pct' },
      roe: { values: [18, 19, 18.5, 20, 21], change_pct: null, change_pp: 3.0, verdict: 'improving', unit: 'pct' },
    },
    overall: 'growing',
  },
  fair_value_warnings: [],
};

describe('Screener page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    setLocale('en-US');
    setNumberFormat('dot-comma');
    screenerMock.lists.mockResolvedValue(LISTS);
    screenerMock.rows.mockResolvedValue(ROWS);
    screenerMock.status.mockResolvedValue(LISTS[0]);
    screenerMock.detail.mockResolvedValue(DETAIL);
    screenerMock.symbols.mockResolvedValue(SYMBOLS);
    screenerMock.addSymbols.mockResolvedValue({ list_id: 1, added: 1, removed: 0, total: 4 });
    screenerMock.createList.mockResolvedValue({ id: 2, name: 'New', total: 0, synced: 0, status: 'idle' });
    screenerMock.renameList.mockResolvedValue({ ...LISTS[0], name: 'US large caps' });
    screenerMock.deleteList.mockResolvedValue(null);
    screenerMock.removeSymbol.mockResolvedValue({ list_id: 1, added: 0, removed: 1, total: 2 });
    screenerMock.removeSymbols.mockResolvedValue({ list_id: 1, added: 0, removed: 1, total: 2 });
    screenerMock.startSync.mockResolvedValue({ ...LISTS[0], running: true });
  });

  afterEach(cleanup);

  it('renders the list rows and the clustered bands', async () => {
    const { container } = render(Page);

    expect(await screen.findByText('AAPL')).toBeTruthy();
    expect(screen.getByText('MSFT')).toBeTruthy();
    expect(screen.getByText('JPM')).toBeTruthy();
    expect(screen.getByText('3 of 3 rows')).toBeTruthy();
    expect(container.querySelector('.band-green')).toBeTruthy();
  });

  it('migrates a legacy screen without the quality rails', async () => {
    localStorage.setItem(
      'screener:S&P 500',
      JSON.stringify({
        filters: { text: '', ranges: {}, categories: {} },
        sortLayers: [],
        visible: ['sector', 'price_growth_1y_pct', 'pe'],
      }),
    );

    render(Page);
    await screen.findByText('AAPL');

    expect(screen.getByText('Quality')).toBeTruthy();
    expect(screen.getByText('Trends')).toBeTruthy();
    await waitFor(() => {
      const saved = JSON.parse(localStorage.getItem('screener:list:1'));
      expect(saved.version).toBe(SCREENER_STATE_VERSION);
      expect(saved.visible).toEqual(expect.arrayContaining(['quality', 'trends']));
    });
    expect(localStorage.getItem('screener:S&P 500')).toBeNull();
  });

  it('respects a versioned screen with the rails hidden', async () => {
    localStorage.setItem(
      'screener:list:1',
      JSON.stringify({
        version: SCREENER_STATE_VERSION,
        filters: { text: '', ranges: {}, categories: {} },
        sortLayers: [],
        visible: ['sector', 'price_growth_1y_pct', 'pe'],
      }),
    );

    render(Page);
    await screen.findByText('AAPL');

    expect(screen.queryByText('Quality')).toBeNull();
    expect(screen.queryByText('Trends')).toBeNull();
  });

  it('renders the list block and the new column labels', async () => {
    render(Page);
    await screen.findByText('AAPL');

    expect(screen.getByRole('heading', { name: 'S&P 500' })).toBeTruthy();
    expect(screen.getByText('Switch list')).toBeTruthy();
    expect(screen.getByText('1y')).toBeTruthy();
    expect(screen.getByText('Revenue')).toBeTruthy();
    expect(screen.getAllByText('Technology')).toHaveLength(2);

    const headers = screen.getAllByRole('columnheader');
    expect(headers[0].textContent).toContain('Ticker / Name');
    expect(headers[1].textContent).toContain('Quality');
    expect(headers[2].textContent).toContain('Trends');
    expect(headers[3].textContent).toContain('1y');
    expect(headers[3].getAttribute('title')).toContain('Stock price 1y');
    expect(screen.queryByText('Sector')).toBeNull();
  });

  it('quick-adds a ticker to the current list', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: 'nvda' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(screenerMock.addSymbols).toHaveBeenCalledWith(1, 'NVDA'));
    await waitFor(() => expect(screenerMock.startSync).toHaveBeenCalledWith(1));
  });

  it('limits the overall trend filter to the overall values', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Quality filters' }));
    const trend = screen.getByLabelText('Trend');

    expect([...trend.options].map((option) => option.textContent)).toEqual([
      'Any',
      'Growing',
      'Stable',
      'Mixed',
      'Deteriorating',
      'Insufficient',
    ]);
  });

  it('uses category labels when sorting by trend', async () => {
    const { container } = render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Sort' }));
    await fireEvent.change(screen.getByLabelText('Field'), { target: { value: 'trend' } });

    const order = screen.getByLabelText('Order');
    expect([...order.options].map((option) => option.textContent)).toEqual(['Best first', 'Worst first']);

    await fireEvent.click(screen.getByRole('button', { name: 'Add layer' }));
    expect(container.querySelector('.sort-dir')?.textContent).toContain('Best first');
  });

  it('cycles a column sort off on the third header click', async () => {
    render(Page);
    await screen.findByText('AAPL');

    const header = screen.getByRole('columnheader', { name: /ROE/ });
    const button = within(header).getByRole('button');

    await fireEvent.click(button);
    expect(button.textContent).toContain('▼');

    await fireEvent.click(button);
    expect(button.textContent).toContain('▲');

    await fireEvent.click(button);
    expect(button.textContent).not.toMatch(/[▲▼]/);
  });

  it('explains an existing ticker instead of adding it twice', async () => {
    screenerMock.addSymbols.mockResolvedValue({ list_id: 1, added: 0, removed: 0, total: 3 });
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: 'AAPL' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Already in this list.')).toBeTruthy();
  });

  it('rejects an invalid ticker without calling the API', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.input(screen.getByRole('textbox', { name: 'Add ticker' }), {
      target: { value: '!!!' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Not a valid ticker.')).toBeTruthy();
    expect(screenerMock.addSymbols).not.toHaveBeenCalled();
  });

  it('filters the rows by sector', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
    await fireEvent.change(screen.getByLabelText('Sector'), { target: { value: 'Financials' } });

    expect(screen.getByText('JPM')).toBeTruthy();
    expect(screen.queryByText('AAPL')).toBeNull();
    expect(screen.queryByText('MSFT')).toBeNull();
    expect(screen.getByText('1 of 3 rows')).toBeTruthy();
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

  it('shows checklist dots and trend bars in every row', async () => {
    const { container } = render(Page);
    await screen.findByText('AAPL');

    expect(container.querySelectorAll('.quality-dot')).toHaveLength(24);
    expect(container.querySelectorAll('.trend-bar')).toHaveLength(15);
    expect(screen.getByText(/8\/8/)).toBeTruthy();
  });

  it('filters the rows by a checklist criterion', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Quality filters' }));
    await fireEvent.change(screen.getByLabelText(/ROE/), { target: { value: 'pass' } });

    expect(screen.queryByText('JPM')).toBeNull();
    expect(screen.getByText('2 of 3 rows')).toBeTruthy();
  });

  it('expands the analysis inline for a row', async () => {
    render(Page);
    await fireEvent.click(await screen.findByText('AAPL'));

    await waitFor(() => expect(screenerMock.detail).toHaveBeenCalledWith(1, 'AAPL'));
    expect(await screen.findByText('Buffett-style checklist')).toBeTruthy();
  });

  it('adds tickers through the manage lists modal', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Manage lists' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByRole('heading', { name: 'S&P 500' });
    await fireEvent.input(within(dialog).getByPlaceholderText(/AAPL/), {
      target: { value: 'NVDA' },
    });
    await fireEvent.click(within(dialog).getByRole('button', { name: 'Add tickers' }));

    await waitFor(() => expect(screenerMock.addSymbols).toHaveBeenCalledWith(1, 'NVDA'));
  });

  it('removes tickers through the manage lists modal', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Manage lists' }));
    const dialog = await screen.findByRole('dialog');
    const checkboxes = await within(dialog).findAllByRole('checkbox');

    await fireEvent.click(checkboxes[0]);
    await fireEvent.click(within(dialog).getByRole('button', { name: /Remove selected/ }));

    await waitFor(() => expect(screenerMock.removeSymbols).toHaveBeenCalledWith(1, ['AAPL']));
  });

  it('renames and creates lists through the modal', async () => {
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Manage lists' }));
    const dialog = await screen.findByRole('dialog');

    const nameInput = await within(dialog).findByDisplayValue('S&P 500');
    await fireEvent.input(nameInput, {
      target: { value: 'US large caps' },
    });
    await fireEvent.click(within(dialog).getByRole('button', { name: 'Rename' }));
    await waitFor(() => expect(screenerMock.renameList).toHaveBeenCalledWith(1, 'US large caps'));

    const newListInput = await within(dialog).findByPlaceholderText(/List name/);
    await fireEvent.input(newListInput, {
      target: { value: 'New list' },
    });
    await fireEvent.click(within(dialog).getByRole('button', { name: 'New list' }));
    await waitFor(() => expect(screenerMock.createList).toHaveBeenCalledWith('New list'));
  });

  it('deletes a list after confirmation', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(Page);
    await screen.findByText('AAPL');

    await fireEvent.click(screen.getByRole('button', { name: 'Manage lists' }));
    const dialog = await screen.findByRole('dialog');

    await fireEvent.click(await within(dialog).findByRole('button', { name: 'Delete list' }));

    await waitFor(() => expect(screenerMock.deleteList).toHaveBeenCalledWith(1));
    confirm.mockRestore();
  });

  it('shows the empty state when there are no lists', async () => {
    screenerMock.lists.mockResolvedValue([]);

    render(Page);

    expect(await screen.findByText('No lists yet')).toBeTruthy();
  });
});
