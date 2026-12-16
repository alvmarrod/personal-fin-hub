import { describe, it, expect } from 'vitest';
import { countrySplit, countryColors, buildChartDatasets } from '../utils/taxView.js';

describe('tax view helpers', () => {
  it('splits computed and confirmed taxes per country', () => {
    const year = {
      computed_by_country: [{ country_code: 'ES', total: 296.95 }],
      confirmed_by_country: [
        { country_code: 'ES', total: 20 },
        { country_code: 'JP', total: 10 },
        { country_code: null, total: 5 },
      ],
    };
    expect(countrySplit(year)).toEqual([
      { country_code: 'ES', computed: 296.95, confirmed: 20 },
      { country_code: 'JP', computed: null, confirmed: 10 },
      { country_code: null, computed: null, confirmed: 5 },
    ]);
  });

  it('omits countries with no computed or confirmed amount', () => {
    expect(countrySplit({ computed_by_country: [], confirmed_by_country: [] })).toEqual([]);
  });

  it('keeps one color per country and a neutral color for unset', () => {
    const colors = countryColors([
      {
        computed_by_country: [{ country_code: 'ES', total: 10 }],
        confirmed_by_country: [{ country_code: 'JP', total: 1 }],
      },
    ]);
    expect(colors.get('ES')).toBeTruthy();
    expect(colors.get('JP')).toBeTruthy();
    expect(colors.get(null)).toBe('#adb5bd');
    expect(colors.get('ES')).not.toBe(colors.get('JP'));
  });

  it('builds computed and confirmed datasets per country', () => {
    const years = [
      {
        fiscal_year: 2025,
        total_tax_owed: 100,
        total_confirmed: 30,
        computed_by_country: [{ country_code: 'ES', total: 100 }],
        confirmed_by_country: [
          { country_code: 'ES', total: 20 },
          { country_code: 'JP', total: 10 },
        ],
      },
    ];
    const colors = countryColors(years);
    const datasets = buildChartDatasets(
      years,
      colors,
      { computed: 'Computed', confirmed: 'Confirmed' },
      (code) => code,
      'Not set',
    );
    expect(datasets.map((d) => [d.stack, d.label, d.data])).toEqual([
      ['computed', 'Computed · ES', [100]],
      ['confirmed', 'Confirmed · ES', [20]],
      ['confirmed', 'Confirmed · JP', [10]],
    ]);
  });
});
