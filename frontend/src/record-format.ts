const templateNumber = /^[A-K](?:\d+(?:[.．]\d+)*(?:[.．](?!\d)\s*|\s+|(?=\p{Script=Han}))|[.．]\s*)(?=\S)/u;

export function recordFieldLabel(name: string) {
  return name.replace(templateNumber, '');
}

function moveDecimal(source: string, places: number) {
  const match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(source.trim());
  if (!match) return null;
  const [, sign, whole, fraction = ''] = match;
  const point = whole.length + places;
  let digits = whole + fraction;
  if (point >= digits.length) return sign + (digits + '0'.repeat(point - digits.length)).replace(/^0+(?=\d)/, '');
  if (point <= 0) return sign + '0.' + '0'.repeat(-point) + digits;
  digits = digits.slice(0, point).replace(/^0+(?=\d)/, '') + '.' + digits.slice(point);
  return sign + digits;
}

export function displayValue(value: string | null, format?: string | null) {
  if (value === null) return '';
  return format?.endsWith('%') ? moveDecimal(value, 2) ?? value : value;
}

export function storedValue(value: string, format?: string | null) {
  if (!value.trim()) return null;
  if (!format?.endsWith('%')) return value;
  const stored = moveDecimal(value, -2);
  if (stored === null) throw new Error('请输入有效的百分数。');
  return stored;
}

export function historyValue(value: string | null, format?: string | null) {
  return value === null ? '空白' : displayValue(value, format) + (format?.endsWith('%') ? '%' : '');
}
