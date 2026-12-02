export function parseYuan(input: string): number | null {
  const value = input.trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, decimal = ''] = value.split('.');
  const fen = BigInt(whole) * 100n + BigInt(decimal.padEnd(2, '0'));
  return fen <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(fen) : null;
}

export function fenToYuan(value: number | string | null | undefined): string {
  if (value === null || value === undefined || !/^-?\d+$/.test(String(value))) return '—';
  const fen = BigInt(value);
  const absolute = fen < 0n ? -fen : fen;
  return `${fen < 0n ? '-' : ''}${absolute / 100n}.${String(absolute % 100n).padStart(2, '0')}`;
}
export function money(value: number | string | null | undefined): string {
  const amount = fenToYuan(value);
  if (amount === '—') return amount;
  const [whole, decimal] = amount.split('.');
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${decimal}`;
}
export function margin(value: unknown): string { return typeof value === 'number' ? `${(value / 100).toFixed(2)}%` : '—'; }
