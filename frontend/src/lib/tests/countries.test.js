import { describe, it, expect } from 'vitest';
import { COUNTRY_CODES, countryLabel, countryOptions } from '../utils/countries.js';

describe('countries', () => {
  it('covers the ISO list with the countries used by the tax engine', () => {
    expect(COUNTRY_CODES.length).toBeGreaterThan(240);
    for (const code of ['ES', 'JP', 'US', 'DE']) expect(COUNTRY_CODES).toContain(code);
  });

  it('localizes names and falls back to the code', () => {
    expect(countryLabel('ES', 'en')).toBe('Spain');
    expect(countryLabel('ES', 'es')).toBe('España');
    expect(countryLabel('ZZ', 'en')).toBe('ZZ');
    expect(countryLabel('', 'en')).toBe('');
  });

  it('returns sorted select options', () => {
    const options = countryOptions('en');
    const spain = options.find((o) => o.value === 'ES');
    expect(spain.label).toBe('Spain');
    const labels = options.map((o) => o.label);
    expect(labels.indexOf('Japan')).toBeLessThan(labels.indexOf('Spain'));
  });
});
