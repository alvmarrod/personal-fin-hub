import { describe, expect, it } from 'vitest';
import { applyFilters, bandFor, buildSortLayer, clusterCuts, computeBands, sortLabelKey, sortRows } from '$lib/utils/screening.js';

const fields = {
  roe_pct: { key: 'roe_pct', band: 'cluster', higherIsBetter: true },
  debt_to_equity_pct: { key: 'debt_to_equity_pct', band: 'cluster', higherIsBetter: false },
  price_growth_1y_pct: { key: 'price_growth_1y_pct', band: 'sign' },
  recommendation: { key: 'recommendation', band: 'category' },
  trend: { key: 'trend', band: 'category' },
  margin_of_safety_pct: { key: 'margin_of_safety_pct', band: 'cluster', higherIsBetter: true },
};

const rows = [
  { market_code: 'AAA', name: 'Alpha', sector: 'Tech', roe_pct: 25, debt_to_equity_pct: 10, price_growth_1y_pct: 20, recommendation: 'buy', margin_of_safety_pct: 30 },
  { market_code: 'BBB', name: 'Beta', sector: 'Tech', roe_pct: 15, debt_to_equity_pct: 60, price_growth_1y_pct: -5, recommendation: 'hold', margin_of_safety_pct: 5 },
  { market_code: 'CCC', name: 'Gamma', sector: 'Banks', roe_pct: 5, debt_to_equity_pct: 150, price_growth_1y_pct: 0, recommendation: 'sell', margin_of_safety_pct: -10 },
  { market_code: 'DDD', name: 'Delta', sector: 'Banks', roe_pct: null, debt_to_equity_pct: null, price_growth_1y_pct: null, recommendation: null, margin_of_safety_pct: null },
];

describe('screening bands', () => {
  it('clusters one column into three ordered cuts', () => {
    const cuts = clusterCuts(rows, 'roe_pct');

    expect(cuts).toHaveLength(2);
    expect(cuts[0]).toBeLessThan(cuts[1]);
    expect(bandFor(fields.roe_pct, 25, cuts)).toBe('green');
    expect(bandFor(fields.roe_pct, 5, cuts)).toBe('red');
  });

  it('reverses the direction for lower-is-better fields', () => {
    const cuts = clusterCuts(rows, 'debt_to_equity_pct');

    expect(bandFor(fields.debt_to_equity_pct, 10, cuts)).toBe('green');
    expect(bandFor(fields.debt_to_equity_pct, 150, cuts)).toBe('red');
  });

  it('colors price growth by sign and recommendation by category', () => {
    expect(bandFor(fields.price_growth_1y_pct, 20)).toBe('green');
    expect(bandFor(fields.price_growth_1y_pct, -5)).toBe('red');
    expect(bandFor(fields.price_growth_1y_pct, 0)).toBeNull();
    expect(bandFor(fields.recommendation, 'buy')).toBe('green');
    expect(bandFor(fields.recommendation, 'hold')).toBe('yellow');
    expect(bandFor(fields.recommendation, 'sell')).toBe('red');
  });

  it('returns no band for a missing value', () => {
    expect(bandFor(fields.roe_pct, null, [10, 20])).toBeNull();
  });

  it('computes every clustered field', () => {
    const bands = computeBands(rows, [fields.roe_pct, fields.debt_to_equity_pct]);

    expect(Object.keys(bands).sort()).toEqual(['debt_to_equity_pct', 'roe_pct']);
  });
});

describe('screening filters', () => {
  it('filters by text across ticker and name', () => {
    expect(applyFilters(rows, { text: 'gam', ranges: {}, categories: {} }).map((row) => row.market_code)).toEqual(['CCC']);
  });

  it('applies inclusive numeric ranges and drops missing values', () => {
    const result = applyFilters(rows, {
      text: '',
      ranges: { roe_pct: { min: '10', max: '25' } },
      categories: {},
    });

    expect(result.map((row) => row.market_code)).toEqual(['AAA', 'BBB']);
  });

  it('filters by checklist criterion and overall trend', () => {
    const withAnalysis = rows.map((row, index) => ({
      ...row,
      criteria: [{ key: 'roe', passed: index < 2 }],
      trend: index === 0 ? 'growing' : 'stable',
    }));

    const pass = applyFilters(withAnalysis, {
      text: '',
      ranges: {},
      categories: {},
      quality: { criteria: { roe: 'pass' }, trend: '' },
    });
    expect(pass.map((row) => row.market_code)).toEqual(['AAA', 'BBB']);

    const growing = applyFilters(withAnalysis, {
      text: '',
      ranges: {},
      categories: {},
      quality: { criteria: {}, trend: 'growing' },
    });
    expect(growing.map((row) => row.market_code)).toEqual(['AAA']);
  });

  it('filters recommendation None across missing and literal none', () => {
    const recommendationRows = [
      { market_code: 'A', recommendation: 'buy' },
      { market_code: 'B', recommendation: null },
      { market_code: 'C', recommendation: 'none' },
      { market_code: 'D', recommendation: '' },
    ];
    const result = applyFilters(recommendationRows, {
      text: '',
      ranges: {},
      categories: { recommendation: 'none' },
    });

    expect(result.map((row) => row.market_code)).toEqual(['B', 'C', 'D']);
  });

  it('applies a category filter', () => {
    const result = applyFilters(rows, {
      text: '',
      ranges: {},
      categories: { sector: 'Banks' },
    });

    expect(result.map((row) => row.market_code)).toEqual(['CCC', 'DDD']);
  });
});

describe('screening sort', () => {
  it('sorts by band first and then by a numeric field', () => {
    const bands = computeBands(rows, [fields.roe_pct, fields.margin_of_safety_pct]);
    const result = sortRows(
      rows,
      [
        { field: 'roe_pct', mode: 'band', dir: 'asc' },
        { field: 'margin_of_safety_pct', mode: 'value', dir: 'desc' },
      ],
      fields,
      bands,
    );

    expect(result.map((row) => row.market_code)).toEqual(['AAA', 'BBB', 'CCC', 'DDD']);
  });

  it('puts nulls last even when the direction is descending', () => {
    const result = sortRows(rows, [{ field: 'roe_pct', mode: 'value', dir: 'desc' }], fields, {});

    expect(result.at(-1).market_code).toBe('DDD');
  });

  it('orders recommendations best first with None between Hold and Sell', () => {
    const recommendationRows = [
      { market_code: 'A', recommendation: 'strong_sell' },
      { market_code: 'B', recommendation: 'sell' },
      { market_code: 'C', recommendation: null },
      { market_code: 'D', recommendation: 'none' },
      { market_code: 'E', recommendation: 'hold' },
      { market_code: 'F', recommendation: 'buy' },
      { market_code: 'G', recommendation: 'outperform' },
      { market_code: 'H', recommendation: 'strong_buy' },
      { market_code: 'I', recommendation: 'underperform' },
    ];

    const best = sortRows(
      recommendationRows,
      [{ field: 'recommendation', mode: 'category', dir: 'desc' }],
      fields,
      {},
    );
    expect(best.map((row) => row.market_code)).toEqual(['H', 'F', 'G', 'E', 'C', 'D', 'B', 'I', 'A']);

    const worst = sortRows(
      recommendationRows,
      [{ field: 'recommendation', mode: 'category', dir: 'asc' }],
      fields,
      {},
    );
    expect(worst.map((row) => row.market_code)).toEqual(['A', 'B', 'I', 'C', 'D', 'E', 'F', 'G', 'H']);
  });

  it('orders overall trends best first and keeps insufficient last', () => {
    const trendRows = [
      { market_code: 'A', trend: 'deteriorating' },
      { market_code: 'B', trend: 'mixed' },
      { market_code: 'C', trend: 'stable' },
      { market_code: 'D', trend: 'growing' },
      { market_code: 'E', trend: 'insufficient' },
      { market_code: 'F', trend: null },
    ];

    const best = sortRows(trendRows, [{ field: 'trend', mode: 'category', dir: 'desc' }], fields, {});
    expect(best.map((row) => row.market_code)).toEqual(['D', 'C', 'B', 'A', 'E', 'F']);

    const worst = sortRows(trendRows, [{ field: 'trend', mode: 'category', dir: 'asc' }], fields, {});
    expect(worst.map((row) => row.market_code)).toEqual(['A', 'B', 'C', 'D', 'E', 'F']);
  });

  it('maps category directions to labels and layers', () => {
    expect(sortLabelKey({ mode: 'category', dir: 'desc' })).toBe('screener.sort.categoryAsc');
    expect(sortLabelKey({ mode: 'category', dir: 'asc' })).toBe('screener.sort.categoryDesc');
    expect(buildSortLayer(fields.trend, 'category-best')).toEqual({
      field: 'trend',
      mode: 'category',
      dir: 'desc',
    });
    expect(buildSortLayer(fields.trend, 'category-worst')).toEqual({
      field: 'trend',
      mode: 'category',
      dir: 'asc',
    });
  });

  it('keeps the original order when there are no layers', () => {
    expect(sortRows(rows, [], fields, {}).map((row) => row.market_code)).toEqual([
      'AAA',
      'BBB',
      'CCC',
      'DDD',
    ]);
  });
});
