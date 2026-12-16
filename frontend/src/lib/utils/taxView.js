const COUNTRY_PALETTE = [
  '#4263eb',
  '#2f9e44',
  '#f08c00',
  '#e03131',
  '#845ef7',
  '#20c997',
  '#ff6b6b',
  '#339af0',
  '#94d82d',
  '#f06595',
];
const UNSET_COLOR = '#adb5bd';

/**
 * Per-year country split: computed liabilities and confirmed taxes merged by
 * country. Empty rows are omitted.
 */
export function countrySplit(year) {
  const rows = new Map();
  for (const entry of year.computed_by_country ?? []) {
    const code = entry.country_code ?? null;
    rows.set(code, { country_code: code, computed: entry.total, confirmed: 0 });
  }
  for (const entry of year.confirmed_by_country ?? []) {
    const code = entry.country_code ?? null;
    const row = rows.get(code) ?? { country_code: code, computed: null, confirmed: 0 };
    row.confirmed = entry.total;
    rows.set(code, row);
  }
  return [...rows.values()]
    .filter((row) => (row.computed ?? 0) !== 0 || row.confirmed !== 0)
    .sort((a, b) => {
      if (a.country_code === b.country_code) return 0;
      if (a.country_code == null) return 1;
      if (b.country_code == null) return -1;
      return a.country_code.localeCompare(b.country_code);
    });
}

/** Stable color per country across the computed and confirmed bars. */
export function countryColors(years) {
  const codes = new Set();
  for (const year of years) {
    for (const entry of year.computed_by_country ?? []) {
      if (entry.country_code) codes.add(entry.country_code);
    }
    for (const entry of year.confirmed_by_country ?? []) {
      if (entry.country_code) codes.add(entry.country_code);
    }
  }
  const colors = new Map();
  [...codes].sort().forEach((code, index) => {
    colors.set(code, COUNTRY_PALETTE[index % COUNTRY_PALETTE.length]);
  });
  colors.set(null, UNSET_COLOR);
  return colors;
}

/** Build stacked chart datasets: computed and confirmed series per country. */
export function buildChartDatasets(years, colors, labels, countryLabel, notSetLabel) {
  const datasets = [];
  const computedCodes = new Set();
  for (const year of years) {
    for (const entry of year.computed_by_country ?? []) computedCodes.add(entry.country_code ?? null);
  }
  if (computedCodes.size === 0) {
    datasets.push({
      label: labels.computed,
      data: years.map((y) => y.total_tax_owed ?? 0),
      color: colors.get(null),
      stack: 'computed',
    });
  } else {
    for (const code of [...computedCodes].sort((a, b) => (a ?? 'zz').localeCompare(b ?? 'zz'))) {
      datasets.push({
        label: `${labels.computed} · ${code ? countryLabel(code) : notSetLabel}`,
        data: years.map(
          (y) => (y.computed_by_country ?? []).find((e) => (e.country_code ?? null) === code)?.total ?? 0,
        ),
        color: colors.get(code) ?? colors.get(null),
        stack: 'computed',
      });
    }
  }
  const confirmedCodes = new Set();
  for (const year of years) {
    for (const entry of year.confirmed_by_country ?? []) confirmedCodes.add(entry.country_code ?? null);
  }
  if (confirmedCodes.size === 0) {
    datasets.push({
      label: labels.confirmed,
      data: years.map((y) => y.total_confirmed ?? 0),
      color: colors.get(null),
      stack: 'confirmed',
    });
  } else {
    for (const code of [...confirmedCodes].sort((a, b) => (a ?? 'zz').localeCompare(b ?? 'zz'))) {
      datasets.push({
        label: `${labels.confirmed} · ${code ? countryLabel(code) : notSetLabel}`,
        data: years.map(
          (y) => (y.confirmed_by_country ?? []).find((e) => (e.country_code ?? null) === code)?.total ?? 0,
        ),
        color: colors.get(code) ?? colors.get(null),
        stack: 'confirmed',
      });
    }
  }
  return datasets;
}
