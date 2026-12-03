export const CRITERION_KEYS = {
  roe: 'analysis.criterion.roe',
  roic: 'analysis.criterion.roic',
  debt_to_equity: 'analysis.criterion.debtToEquity',
  profit_margin: 'analysis.criterion.profitMargin',
  free_cashflow: 'analysis.criterion.fcf',
  growth: 'analysis.criterion.growth',
  margin_of_safety: 'analysis.criterion.marginOfSafety',
  forward_pe: 'analysis.criterion.forwardPe',
};

export const TREND_ROWS = [
  { key: 'revenue', labelKey: 'analysis.trend.revenue', unit: 'amount' },
  { key: 'net_income', labelKey: 'analysis.trend.netIncome', unit: 'amount' },
  { key: 'free_cashflow', labelKey: 'analysis.trend.fcf', unit: 'amount' },
  { key: 'net_margin', labelKey: 'analysis.trend.netMargin', unit: 'pct' },
  { key: 'roe', labelKey: 'analysis.trend.roe', unit: 'pct' },
];

export const TREND_METRICS = TREND_ROWS.map(({ key, labelKey }) => ({ key, labelKey }));
