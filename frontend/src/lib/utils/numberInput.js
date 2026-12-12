/**
 * Convert pasted text into the dot-decimal string a native number input
 * expects. The user's display format decides the ambiguous single separator:
 * "1.234" is 1234 with dot-comma and 1.234 with comma-dot.
 * Returns null when the text is not a number.
 */
export function normalizeNumberText(text, format = 'dot-comma') {
  const cleaned = String(text).trim().replace(/[\s\u00A0\u202F]/g, '');
  if (!/^-?\d[\d.,]*$/.test(cleaned)) return null;

  const negative = cleaned.startsWith('-');
  const body = negative ? cleaned.slice(1) : cleaned;
  if (!/\d/.test(body) || /^[.,]|[.,]$/.test(body)) return null;

  const hasDot = body.includes('.');
  const hasComma = body.includes(',');
  let intPart;
  let fracPart = null;

  if (hasDot && hasComma) {
    const decimalSep = body.lastIndexOf('.') > body.lastIndexOf(',') ? '.' : ',';
    const groupSep = decimalSep === '.' ? ',' : '.';
    const cut = body.lastIndexOf(decimalSep);
    intPart = body.slice(0, cut);
    fracPart = body.slice(cut + 1);
    if (!isGrouping(intPart, groupSep)) return null;
    intPart = intPart.replaceAll(groupSep, '');
  } else if (hasDot || hasComma) {
    const sep = hasDot ? '.' : ',';
    const parts = body.split(sep);
    if (parts.length > 2) {
      if (!isGrouping(body, sep)) return null;
      intPart = body.replaceAll(sep, '');
    } else if (sep === groupingSeparator(format) && parts[0].length <= 3 && parts[1].length === 3) {
      intPart = parts[0] + parts[1];
    } else {
      intPart = parts[0];
      fracPart = parts[1];
    }
  } else {
    intPart = body;
  }

  if (!/^\d+$/.test(intPart) || (fracPart !== null && !/^\d+$/.test(fracPart))) return null;
  return `${negative ? '-' : ''}${intPart}${fracPart === null ? '' : `.${fracPart}`}`;
}

function groupingSeparator(format) {
  return format === 'comma-dot' ? ',' : '.';
}

function isGrouping(text, sep) {
  const groups = text.split(sep);
  if (groups.length < 2) return false;
  const [head, ...rest] = groups;
  return /^\d{1,3}$/.test(head) && rest.every((group) => /^\d{3}$/.test(group));
}
