import { describe, it, expect } from 'vitest';
import { rulesetCountry, countrySplit, countryColors } from '../utils/taxView.js';

describe('tax view helpers', () => {
  it('maps rulesets to their tax country', () => {
    expect(rulesetCountry('spain')).toBe('ES');
    expect(rulesetCountry('japan')).toBe('JP');
    expect(rulesetCountry('default')).toBeNull();
    expect(rulesetCountry('none')).toBeNull();
  });

  it('splits computed and confirmed taxes per country', () => {
    const year = {
      total_tax_owed: 296.95,
      confirmed_by_country: [
        { country_code: 'ES', total: 20 },
        { country_code: 'JP', total: 10 },
        { country_code: null, total: 5 },
      ],
    };
    expect(countrySplit(year, 'spain')).toEqual([
      { country_code: 'ES', computed: 296.95, confirmed: 20 },
      { country_code: 'JP', computed: null, confirmed: 10 },
      { country_code: null, computed: null, confirmed: 5 },
    ]);
  });

  it('omits countries with no computed or confirmed amount', () => {
    expect(countrySplit({ total_tax_owed: null, confirmed_by_country: [] }, 'spain')).toEqual([]);
  });

  it('keeps one color per country and a neutral color for unset', () => {
    const colors = countryColors([{ confirmed_by_country: [{ country_code: 'JP', total: 1 }] }], 'spain');
    expect(colors.get('ES')).toBeTruthy();
    expect(colors.get('JP')).toBeTruthy();
    expect(colors.get(null)).toBe('#adb5bd');
    expect(colors.get('ES')).not.toBe(colors.get('JP'));
  });
});
