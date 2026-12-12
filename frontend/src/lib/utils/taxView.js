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

/** Country whose tax base computes the selected ruleset, when it has one. */
export function rulesetCountry(ruleset) {
  if (ruleset === 'spain') return 'ES';
  if (ruleset === 'japan') return 'JP';
  return null;
}

/**
 * Per-year country split: computed tax on the ruleset country, confirmed taxes
 * on the country recorded on each applied tax row. Empty rows are omitted.
 */
export function countrySplit(year, ruleset) {
  const rows = new Map();
  const computedCountry = rulesetCountry(ruleset);
  if (computedCountry && year.total_tax_owed != null) {
    rows.set(computedCountry, {
      country_code: computedCountry,
      computed: year.total_tax_owed,
      confirmed: 0,
    });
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
export function countryColors(years, ruleset) {
  const codes = new Set();
  for (const year of years) {
    for (const entry of year.confirmed_by_country ?? []) {
      if (entry.country_code) codes.add(entry.country_code);
    }
  }
  const computed = rulesetCountry(ruleset);
  if (computed) codes.add(computed);
  const colors = new Map();
  [...codes].sort().forEach((code, index) => {
    colors.set(code, COUNTRY_PALETTE[index % COUNTRY_PALETTE.length]);
  });
  colors.set(null, UNSET_COLOR);
  return colors;
}
