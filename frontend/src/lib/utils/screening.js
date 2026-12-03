/**
 * Client-side screening: field metadata, 1D k-means bands, filters and
 * multi-layer sort. The universe is small (hundreds of rows), so the browser
 * owns the exploration and the API stays a plain row list.
 */

export const SCREENER_FIELDS = [
  { key: 'sector', labelKey: 'screener.column.sector', group: 'context', format: 'text', band: 'none' },
  { key: 'quality', labelKey: 'screener.quality', group: 'quality', format: 'quality', band: 'none' },
  { key: 'trends', labelKey: 'screener.trends', group: 'quality', format: 'trends', band: 'none' },
  { key: 'price_growth_1y_pct', labelKey: 'screener.column.priceGrowth1y', hintKey: 'screener.column.priceGrowth1yHint', group: 'market', format: 'pct', sign: true, band: 'sign' },
  { key: 'price', labelKey: 'analysis.table.price', group: 'market', format: 'money', band: 'none' },
  { key: 'market_cap', labelKey: 'screener.column.marketCap', group: 'market', format: 'marketCap', band: 'none' },
  { key: 'beta', labelKey: 'screener.column.beta', group: 'market', format: 'number', band: 'none' },
  { key: 'debt_to_equity_pct', labelKey: 'screener.column.debtToEquity', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: false },
  { key: 'roe_pct', labelKey: 'screener.column.roe', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'roic_pct', labelKey: 'screener.column.roic', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'revenue_growth_pct', labelKey: 'screener.column.revenueGrowth', hintKey: 'screener.column.revenueGrowthHint', group: 'fundamentals', format: 'pct', sign: true, band: 'cluster', higherIsBetter: true },
  { key: 'operating_margin_pct', labelKey: 'screener.column.operatingMargin', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'profit_margin_pct', labelKey: 'screener.column.netMargin', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'earnings_growth_pct', labelKey: 'screener.column.earningsGrowth', group: 'fundamentals', format: 'pct', sign: true, band: 'cluster', higherIsBetter: true },
  { key: 'fcf_margin_pct', labelKey: 'screener.column.fcfMargin', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'dividend_yield_pct', labelKey: 'screener.column.dividendYield', group: 'fundamentals', format: 'pct', band: 'cluster', higherIsBetter: true },
  { key: 'pe', labelKey: 'analysis.table.pe', group: 'valuation', format: 'number', band: 'cluster', higherIsBetter: false },
  { key: 'forward_pe', labelKey: 'screener.column.forwardPe', group: 'valuation', format: 'number', band: 'cluster', higherIsBetter: false },
  { key: 'peg', labelKey: 'screener.column.peg', group: 'valuation', format: 'number', band: 'cluster', higherIsBetter: false },
  { key: 'fair_value', labelKey: 'analysis.table.fairValue', group: 'valuation', format: 'money', band: 'none' },
  { key: 'margin_of_safety_pct', labelKey: 'analysis.table.margin', group: 'valuation', format: 'pct', sign: true, band: 'cluster', higherIsBetter: true },
  { key: 'recommendation', labelKey: 'screener.column.recommendation', group: 'analysts', format: 'recommendation', band: 'category' },
  { key: 'target_upside_pct', labelKey: 'screener.column.targetUpside', group: 'analysts', format: 'pct', sign: true, band: 'cluster', higherIsBetter: true },
  { key: 'overall_risk', labelKey: 'screener.column.risk', group: 'analysts', format: 'number', band: 'cluster', higherIsBetter: false },
  { key: 'checklist_score', labelKey: 'analysis.table.score', group: 'quality', format: 'score', band: 'cluster', higherIsBetter: true },
  { key: 'trend', labelKey: 'analysis.table.trend', group: 'quality', format: 'trend', band: 'category' },
];

export const DEFAULT_COLUMNS = [
  'sector',
  'quality',
  'trends',
  'price_growth_1y_pct',
  'debt_to_equity_pct',
  'roe_pct',
  'revenue_growth_pct',
  'operating_margin_pct',
  'pe',
  'peg',
  'recommendation',
  'overall_risk',
  'target_upside_pct',
];

const FIELDS_BY_KEY = Object.fromEntries(SCREENER_FIELDS.map((field) => [field.key, field]));

export const SCREENER_STATE_VERSION = 2;
export const SCREENER_STATE_V2_COLUMNS = ['quality', 'trends'];

const RECOMMENDATION_ORDER = ['strong_sell', 'sell', 'none', 'hold', 'buy', 'strong_buy'];
const RECOMMENDATION_ALIASES = { outperform: 'buy', underperform: 'sell' };
const TREND_ORDER = ['declining', 'deteriorating', 'volatile', 'mixed', 'stable', 'growing', 'improving'];

function numericValues(rows, key) {
  return rows
    .map((row) => row[key])
    .filter((value) => value != null && typeof value === 'number' && Number.isFinite(value))
    .sort((a, b) => a - b);
}

/**
 * One-dimensional k-means with k=3. Returns the two cut points between the
 * sorted cluster centroids. Deterministic: the seeds are quantiles.
 */
export function clusterCuts(rows, key, k = 3) {
  const values = numericValues(rows, key);
  if (values.length === 0) return [];
  const distinct = [...new Set(values)];
  if (distinct.length < 2) return [];
  const groups = Math.min(k, distinct.length);

  let centroids = Array.from({ length: groups }, (_, index) => {
    const position = Math.floor(((index + 0.5) / groups) * distinct.length);
    return distinct[Math.min(position, distinct.length - 1)];
  });

  let assignment = new Array(values.length).fill(0);
  for (let iteration = 0; iteration < 25; iteration += 1) {
    let changed = false;
    for (let index = 0; index < values.length; index += 1) {
      let best = 0;
      let bestDistance = Infinity;
      for (let group = 0; group < centroids.length; group += 1) {
        const distance = Math.abs(values[index] - centroids[group]);
        if (distance < bestDistance) {
          bestDistance = distance;
          best = group;
        }
      }
      if (assignment[index] !== best) {
        assignment[index] = best;
        changed = true;
      }
    }
    const sums = new Array(groups).fill(0);
    const counts = new Array(groups).fill(0);
    for (let index = 0; index < values.length; index += 1) {
      sums[assignment[index]] += values[index];
      counts[assignment[index]] += 1;
    }
    for (let group = 0; group < groups; group += 1) {
      if (counts[group] > 0) centroids[group] = sums[group] / counts[group];
    }
    if (!changed) break;
  }

  const sorted = [...new Set(centroids)].sort((a, b) => a - b);
  const cuts = [];
  for (let index = 1; index < sorted.length; index += 1) {
    cuts.push((sorted[index - 1] + sorted[index]) / 2);
  }
  return cuts;
}

export function computeBands(rows, fields = SCREENER_FIELDS) {
  const bands = {};
  for (const field of fields) {
    if (field.band === 'cluster') bands[field.key] = clusterCuts(rows, field.key);
  }
  return bands;
}

export function categoryBand(field, value) {
  if (value == null) return null;
  if (field.key === 'recommendation') {
    if (value === 'strong_buy' || value === 'buy' || value === 'outperform') return 'green';
    if (value === 'hold') return 'yellow';
    return 'red';
  }
  if (field.key === 'trend') {
    if (value === 'growing' || value === 'improving') return 'green';
    if (value === 'declining' || value === 'deteriorating') return 'red';
    if (value === 'stable' || value === 'mixed' || value === 'volatile') return 'yellow';
  }
  return null;
}

export function bandFor(field, value, cuts = []) {
  if (value == null || (typeof value === 'number' && Number.isNaN(value))) return null;
  if (field.band === 'sign') return value > 0 ? 'green' : value < 0 ? 'red' : null;
  if (field.band === 'category') return categoryBand(field, value);
  if (field.band !== 'cluster') return null;
  if (!cuts.length) return null;

  const groups = cuts.length + 1;
  const index = cuts.filter((cut) => value > cut).length;
  if (groups === 2) {
    const good = field.higherIsBetter ? index === 1 : index === 0;
    return good ? 'green' : 'red';
  }
  const rank = field.higherIsBetter ? index : groups - 1 - index;
  if (rank === groups - 1) return 'green';
  if (rank === 0) return 'red';
  return 'yellow';
}

function normalizeRecommendation(value) {
  if (value == null) return 'none';
  const text = String(value).trim().toLowerCase();
  if (!text || text === 'none') return 'none';
  return RECOMMENDATION_ALIASES[text] ?? text;
}

function categoryRank(field, value) {
  if (field.key === 'recommendation') {
    const index = RECOMMENDATION_ORDER.indexOf(normalizeRecommendation(value));
    return index === -1 ? RECOMMENDATION_ORDER.indexOf('none') : index;
  }
  if (value == null) return null;
  if (field.key === 'trend') {
    const index = TREND_ORDER.indexOf(value);
    return index === -1 ? null : index;
  }
  return null;
}

function compareValues(a, b, layer, field, bands) {
  const left = a[layer.field];
  const right = b[layer.field];
  const rankNulls = layer.mode === 'category' && field.key === 'recommendation';
  if (!rankNulls) {
    if (left == null && right == null) return 0;
    if (left == null) return 1;
    if (right == null) return -1;
  }

  if (layer.mode === 'band') {
    const order = { green: 0, yellow: 1, red: 2 };
    const leftBand = bandFor(field, left, bands[field.key] ?? []);
    const rightBand = bandFor(field, right, bands[field.key] ?? []);
    const leftRank = leftBand ? order[leftBand] : 3;
    const rightRank = rightBand ? order[rightBand] : 3;
    const diff = leftRank - rightRank;
    return layer.dir === 'desc' ? -diff : diff;
  }

  if (layer.mode === 'category') {
    const leftRank = categoryRank(field, left);
    const rightRank = categoryRank(field, right);
    if (leftRank == null && rightRank == null) return 0;
    if (leftRank == null) return 1;
    if (rightRank == null) return -1;
    const diff = leftRank - rightRank;
    return layer.dir === 'desc' ? -diff : diff;
  }

  let diff;
  if (typeof left === 'number' && typeof right === 'number') diff = left - right;
  else diff = String(left).localeCompare(String(right));
  return layer.dir === 'desc' ? -diff : diff;
}

export function sortLabelKey(layer) {
  if (layer.mode === 'band') {
    return layer.dir === 'asc' ? 'screener.sort.bandGreen' : 'screener.sort.bandRed';
  }
  if (layer.mode === 'category') {
    return layer.dir === 'desc' ? 'screener.sort.categoryAsc' : 'screener.sort.categoryDesc';
  }
  return layer.dir === 'asc' ? 'screener.sort.valueAsc' : 'screener.sort.valueDesc';
}

export function buildSortLayer(field, sortMode) {
  if (!field) return null;
  if (field.band === 'category') {
    return {
      field: field.key,
      mode: 'category',
      dir: sortMode === 'category-worst' ? 'asc' : 'desc',
    };
  }
  let mode = 'value';
  let dir = 'desc';
  if (sortMode === 'value-asc') dir = 'asc';
  else if (sortMode === 'band-green') {
    mode = 'band';
    dir = 'asc';
  } else if (sortMode === 'band-red') {
    mode = 'band';
    dir = 'desc';
  }
  return { field: field.key, mode, dir };
}

export function sortRows(rows, layers, fields = FIELDS_BY_KEY, bands = {}) {
  if (!layers.length) return rows;
  return rows
    .map((row, index) => ({ row, index }))
    .sort((a, b) => {
      for (const layer of layers) {
        const field = fields[layer.field];
        if (!field) continue;
        const diff = compareValues(a.row, b.row, layer, field, bands);
        if (diff !== 0) return diff;
      }
      return a.row.market_code.localeCompare(b.row.market_code);
    })
    .map((entry) => entry.row);
}

export function applyFilters(rows, filters) {
  let result = rows;
  const text = (filters.text ?? '').trim().toLowerCase();
  if (text) {
    result = result.filter((row) =>
      [row.market_code, row.name, row.sector].some((value) => String(value ?? '').toLowerCase().includes(text)),
    );
  }
  for (const [key, range] of Object.entries(filters.ranges ?? {})) {
    const min = range?.min === '' || range?.min == null ? null : Number(range.min);
    const max = range?.max === '' || range?.max == null ? null : Number(range.max);
    if (Number.isNaN(min)) continue;
    if (Number.isNaN(max)) continue;
    if (min == null && max == null) continue;
    result = result.filter((row) => {
      const value = row[key];
      if (value == null) return false;
      if (min != null && value < min) return false;
      if (max != null && value > max) return false;
      return true;
    });
  }
  for (const [key, value] of Object.entries(filters.categories ?? {})) {
    if (!value) continue;
    if (key === 'recommendation') {
      const normalized = normalizeRecommendation(value);
      result = result.filter((row) => normalizeRecommendation(row.recommendation) === normalized);
      continue;
    }
    result = result.filter((row) => String(row[key] ?? '') === value);
  }
  const quality = filters.quality ?? {};
  for (const [key, state] of Object.entries(quality.criteria ?? {})) {
    if (!state || state === 'any') continue;
    result = result.filter((row) => {
      const criterion = (row.criteria ?? []).find((item) => item.key === key);
      if (!criterion || criterion.passed == null) return false;
      return state === 'pass' ? criterion.passed : !criterion.passed;
    });
  }
  if (quality.trend) result = result.filter((row) => row.trend === quality.trend);
  return result;
}

export function fieldByKey(key) {
  return FIELDS_BY_KEY[key];
}
