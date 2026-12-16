import { api } from './client';
import { createCrud } from './crud';

export const analytics = {
  dashboard: (displayCurrency = 'EUR') => api.get(`/analytics/dashboard?display_currency=${encodeURIComponent(displayCurrency)}`),
  holdings: () => api.get('/analytics/holdings'),
  allocation: (dimension = 'layer', displayCurrency = null) => {
    const params = new URLSearchParams({ dimension });
    if (displayCurrency) params.set('display_currency', displayCurrency);
    return api.get(`/analytics/allocation?${params}`);
  },
  cashFlow: (params = {}) => {
    const q = new URLSearchParams({
      group_by: params.groupBy || 'month',
      ...(params.startDate && { start_date: params.startDate }),
      ...(params.endDate && { end_date: params.endDate }),
    });
    if (params.displayCurrency) q.set('display_currency', params.displayCurrency);
    return api.get(`/analytics/cash-flow?${q}`);
  },
  cashFlowTransactions: (params = {}) => {
    const q = new URLSearchParams({
      group_by: params.groupBy || 'month',
      period: params.period,
      type: params.type,
      currency: params.currency,
      ...(params.category !== undefined && params.category !== null && { category: params.category }),
      ...(params.startDate && { start_date: params.startDate }),
      ...(params.endDate && { end_date: params.endDate }),
    });
    if (params.displayCurrency) q.set('display_currency', params.displayCurrency);
    return api.get(`/analytics/cash-flow/transactions?${q}`);
  },
  dividends: (params = {}) => {
    const q = new URLSearchParams({
      ...(params.startDate && { start_date: params.startDate }),
      ...(params.endDate && { end_date: params.endDate }),
      ...(params.displayCurrency && { display_currency: params.displayCurrency }),
    }).toString();
    return api.get(`/analytics/dividends?${q}`);
  },
  feesTaxes: (params = {}) => {
    const q = new URLSearchParams({
      ...(params.startDate && { start_date: params.startDate }),
      ...(params.endDate && { end_date: params.endDate }),
    }).toString();
    return api.get(`/analytics/fees-taxes?${q}`);
  },
  performance: (displayCurrency = 'EUR', locale = '') => {
    const params = new URLSearchParams({ display_currency: displayCurrency });
    if (locale) params.set('locale', locale);
    return api.get(`/analytics/performance?${params}`);
  },
  realizedGains: () => api.get('/analytics/realized-gains'),
  taxablePnl: (displayCurrency = 'EUR', locale = '', ruleset = '') => {
    const params = new URLSearchParams({ display_currency: displayCurrency });
    if (locale) params.set('locale', locale);
    if (ruleset) params.set('ruleset', ruleset);
    return api.get(`/analytics/taxable-pnl?${params}`);
  },
  taxablePnlExtended: (displayCurrency = 'EUR', locale = '', ruleset = '') => {
    const params = new URLSearchParams({ display_currency: displayCurrency });
    if (locale) params.set('locale', locale);
    if (ruleset) params.set('ruleset', ruleset);
    return api.get(`/analytics/taxable-pnl-extended?${params}`);
  },
  historical: (startDate, endDate, interval = 'month', entityId = null, displayCurrency = null) => {
    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      interval,
    });
    if (entityId) params.set('entity_id', entityId);
    if (displayCurrency) params.set('display_currency', displayCurrency);
    return api.get(`/analytics/historical?${params}`);
  },
  cashBalances: () => api.get('/analytics/cash-balances'),
  historicalByAssetClass: (startDate, endDate, interval = 'month', entityId = null, displayCurrency = null) => {
    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      interval,
    });
    if (entityId) params.set('entity_id', entityId);
    if (displayCurrency) params.set('display_currency', displayCurrency);
    return api.get(`/analytics/historical-by-asset-class?${params}`);
  },
  cashByCurrencyHistory: (startDate, endDate, interval = 'month', entityId = null, currency = null) => {
    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      interval,
    });
    if (entityId) params.set('entity_id', entityId);
    if (currency) params.set('currency', currency);
    return api.get(`/analytics/cash-by-currency-history?${params}`);
  },
  holdingsByEntity: (displayCurrency = null) => {
    const params = new URLSearchParams();
    if (displayCurrency) params.set('display_currency', displayCurrency);
    return api.get(`/analytics/holdings-by-entity?${params}`);
  },
  incomeBySource: (params = {}) => {
    const q = new URLSearchParams({
      group_by: params.groupBy || 'month',
      ...(params.startDate && { start_date: params.startDate }),
      ...(params.endDate && { end_date: params.endDate }),
    });
    if (params.displayCurrency) q.set('display_currency', params.displayCurrency);
    return api.get(`/analytics/income-by-source?${q}`);
  },
  projectedIncome: (params = {}) => {
    const q = new URLSearchParams();
    if (params.startDate) q.set('start_date', params.startDate);
    if (params.endDate) q.set('end_date', params.endDate);
    if (params.displayCurrency) q.set('display_currency', params.displayCurrency);
    return api.get(`/analytics/projected-income?${q}`);
  },
  investmentMarketCycle: (scope) =>
    api.get(`/analytics/investment-market-cycle?scope=${encodeURIComponent(scope)}`),
};

// Market-cycle scopes for the selector. `ready` marks scopes whose data sources
// are wired (only Spain/Eurozone today); not-ready scopes render disabled.
export const MARKET_CYCLE_SCOPES = [
  { key: 'global', labelKey: 'marketCycle.scope.world', ready: false },
  { key: 'usa', labelKey: 'marketCycle.scope.usa', ready: true },
  { key: 'japan', labelKey: 'marketCycle.scope.japan', ready: false },
  { key: 'spain-eurozone', labelKey: 'marketCycle.scope.spainEurozone', ready: true },
];

export const currenciesApi = {
  getList: () => api.get('/currencies'),
  getLatestRate: (code, base = 'EUR') =>
    api.get(`/currencies/rates/${encodeURIComponent(code)}/${encodeURIComponent(base)}`),
  getRateHistory: (code, base = 'EUR') =>
    api.get(`/currencies/rates/${encodeURIComponent(code)}/${encodeURIComponent(base)}/history`),
};

export const crud = {
  entities: {
    ...createCrud('entities'),
    getDependents: (id) => api.get(`/entities/${id}/dependents`),
  },
  currencies: createCrud('currencies'),
  marketAssets: createCrud('market-assets'),
  portfolioAssets: {
    ...createCrud('portfolio-assets'),
    getManualValues: (id) => api.get(`/portfolio-assets/${id}/manual-values`),
    createManualValue: (id, data) => api.post(`/portfolio-assets/${id}/manual-values`, data),
    deleteManualValue: (id, valueId) => api.del(`/portfolio-assets/${id}/manual-values/${valueId}`),
  },
  prices: createCrud('prices'),
  transactions: {
    ...createCrud('transactions'),
    heldAssets: (entityId, at, excludeTransactionId) =>
      api.get(
        `/transactions/held-assets?entity_id=${entityId}&at=${encodeURIComponent(at)}` +
          (excludeTransactionId ? `&exclude_transaction_id=${excludeTransactionId}` : '')
      ),
  },
  transactionFees: createCrud('transaction-fees'),
  transactionTaxes: createCrud('transaction-taxes'),
  schedules: createCrud('schedules'),
  fiscalExemptions: createCrud('fiscal-exemptions'),
  fiscalPeriods: createCrud('fiscal-periods'),
  taxBases: createCrud('tax-bases'),
  taxLiabilities: createCrud('tax-liabilities'),
  balanceSnapshots: createCrud('balance-snapshots'),
  taxDefinitions: createCrud('tax-definitions'),
  brokerFeeDefinitions: createCrud('broker-fee-definitions'),
};
