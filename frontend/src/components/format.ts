export function formatMoney(amount: number): string {
  return amount.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
}

type Amounts = { status: string; invoice_amount: number; amount_paid: number; balance_due?: number }

/**
 * The paid and outstanding amounts to show. Settling counts as paid in full, but
 * the saved amount_paid keeps only the payments that were actually recorded.
 */
export function shownAmounts({ status, invoice_amount, amount_paid, balance_due }: Amounts): { paid: number; balance: number } {
  if (status === 'paid') return { paid: invoice_amount, balance: 0 }
  return { paid: amount_paid, balance: balance_due ?? invoice_amount - amount_paid }
}

export function formatOverdue(days: number): string {
  if (days <= 0) return 'Not overdue'
  return days === 1 ? '1 day' : `${days} days`
}

/** "2026-11-15" as a local date, so it never shifts a day. Null for anything else. */
function parseIsoDate(isoDate: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate)
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null
}

export function isIsoDate(value: unknown): value is string {
  return typeof value === 'string' && parseIsoDate(value) !== null
}

/** "2026-11-15" → "Nov 15, 2026". */
export function formatPromiseDate(isoDate: string): string {
  return parseIsoDate(isoDate)?.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) ?? isoDate
}

/** "2026-11-15" → "Sunday, November 15, 2026", for a date someone is about to approve. */
export function formatLongDate(isoDate: string): string {
  return parseIsoDate(isoDate)?.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }) ?? isoDate
}

/** The YYYY-MM-DD date *days* before *today*. */
export function isoDaysAgo(days: number, today: Date): string {
  const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - days)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** True when the promised YYYY-MM-DD date is before *today* (the due day itself still counts). */
export function isPromiseMissed(isoDate: string, today: Date): boolean {
  const promised = parseIsoDate(isoDate)
  if (!promised) return false
  const startOfToday = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  return promised < startOfToday
}
