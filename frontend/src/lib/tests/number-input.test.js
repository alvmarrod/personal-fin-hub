import { describe, it, expect } from 'vitest';
import { normalizeNumberText } from '../utils/numberInput.js';

describe('normalizeNumberText', () => {
  it('reads fully formatted values in both display formats', () => {
    expect(normalizeNumberText('1.234,56', 'dot-comma')).toBe('1234.56');
    expect(normalizeNumberText('1,234.56', 'comma-dot')).toBe('1234.56');
    expect(normalizeNumberText('1 234,56', 'dot-comma')).toBe('1234.56');
    expect(normalizeNumberText('-1.234,56', 'dot-comma')).toBe('-1234.56');
  });

  it('uses the display format for an ambiguous single separator', () => {
    expect(normalizeNumberText('1.234', 'dot-comma')).toBe('1234');
    expect(normalizeNumberText('1,234', 'comma-dot')).toBe('1234');
    expect(normalizeNumberText('1.234', 'comma-dot')).toBe('1.234');
    expect(normalizeNumberText('1,234', 'dot-comma')).toBe('1.234');
  });

  it('reads plain dot decimals the same in both formats', () => {
    expect(normalizeNumberText('1234.56', 'dot-comma')).toBe('1234.56');
    expect(normalizeNumberText('1234.56', 'comma-dot')).toBe('1234.56');
    expect(normalizeNumberText('1234', 'dot-comma')).toBe('1234');
  });

  it('reads a decimal comma when no grouping is present', () => {
    expect(normalizeNumberText('1234,56', 'dot-comma')).toBe('1234.56');
    expect(normalizeNumberText('0,5', 'comma-dot')).toBe('0.5');
  });

  it('rejects text that is not a number', () => {
    for (const value of ['', 'abc', '1.2.3', '12.34.567', '1,23,456', '1.', '.5', '1e5', '€12']) {
      expect(normalizeNumberText(value, 'dot-comma')).toBeNull();
    }
  });
});
