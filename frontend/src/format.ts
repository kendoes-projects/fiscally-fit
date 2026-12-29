const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const usd0 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

export const money = (n: number | null | undefined) => (n === null || n === undefined ? '—' : usd.format(n))
export const money0 = (n: number | null | undefined) => (n === null || n === undefined ? '—' : usd0.format(n))
export const signed = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '') + usd.format(Math.abs(n))

export function pctChange(cur: number, prev: number): string | null {
  if (!prev) return null
  const p = Math.round(((cur - prev) / prev) * 100)
  return `${p >= 0 ? '▲' : '▼'} ${Math.abs(p)}%`
}

export function iso(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

export function parseIso(s: string): Date {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function shortDate(s: string): string {
  return parseIso(s).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

/** A moment, short: "Dec 29, 6:00 AM". */
export const when = (s: string) =>
  new Date(s).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Transactions for one budget this month: its category (or everything, for "All spending"). */
export function budgetLink(b: { category_id: number | null; name: string }, day = new Date()): string {
  const start = iso(new Date(day.getFullYear(), day.getMonth(), 1))
  const end = iso(new Date(day.getFullYear(), day.getMonth() + 1, 0))
  const cat = b.category_id ? `category=${encodeURIComponent(b.name)}&` : ''
  return `/transactions?${cat}start=${start}&end=${end}`
}
