import { MONTHS } from '../../format'

export interface Cell { total: number; synced: number; manual: number; locked?: boolean }

export interface Row {
  key: string; kind: 'bill' | 'contribution'; category_id: number | null; split: string; contributor: string | null
  label: string; color: string; editable: boolean; months: (Cell | null)[]; total: number; average: number | null
}

export interface Grid {
  year: number; people: { a: string; b: string }; rows: Row[]
  summary: { total: number; share_a: number; share_b: number; put_in_a: number; put_in_b: number; owed_a: number; owed_b: number }[]
}

export interface DetailTx {
  id: number; posted: string; amount: number; payee: string; description: string; account: string
  category: string | null; row: string; kind: 'bill' | 'contribution'; split: string | null
  split_code: string | null; split_a_pct: number | null; contributor: string | null; manual: boolean
  posted_month?: string; for_month?: string | null; moved?: boolean; not_counted?: boolean; pending?: boolean
}

export interface Detail {
  year: number; month: number; key: string | null; kind: string | null; label: string | null
  transactions: DetailTx[]; total: number; synced: number; manual: number
  category_id?: number | null; category_name?: string | null; early_days?: number | null; locked?: boolean
}
// What to show when a cell is opened: one row's cell, or every bill / every deposit for a calculated row.

// What to show when a cell is opened: one row's cell, or every bill / every deposit for a calculated row.
export interface DetailAsk {
  month: number; title: string; key?: string; kind?: 'bill' | 'contribution'; category?: string | null; note?: string
  person?: 'a' | 'b'           // share / still-owes views: whose part to show
  owes?: { share: number; putIn: number; owed: number }
}

export const cents = (n: number) => Math.round(n * 100) / 100
// One person's part of a bill, the same way the server splits it.

// One person's part of a bill, the same way the server splits it.
export function partOf(t: DetailTx, who: 'a' | 'b'): { shared: number; only: number } {
  if (t.split_code === 'a' || t.split_code === 'b') return { shared: 0, only: t.split_code === who ? t.amount : 0 }
  if (t.split_code === 'custom' && t.split_a_pct !== null) {
    const a = cents(t.amount * t.split_a_pct / 100)
    return { shared: 0, only: who === 'a' ? a : cents(t.amount - a) }
  }
  return { shared: t.amount, only: 0 }
}

export function shareTotal(txs: DetailTx[], who: 'a' | 'b') {
  let shared = 0, only = 0
  for (const t of txs) { const p = partOf(t, who); shared += p.shared; only += p.only }
  const half = cents(shared / 2)
  return cents((who === 'a' ? half : cents(shared - half)) + only)
}

export const fmt = (n: number) => n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function parse(text: string): number | null | 'bad' {
  const t = text.trim().replace(/[$,\s]/g, '')
  if (t === '' || t === '-' || t === '—') return null
  const n = Number(t)
  return Number.isFinite(n) ? Math.round(n * 100) / 100 : 'bad'
}

export function lastDay(year: number, month: number) {
  return `${year}-${String(month).padStart(2, '0')}-${String(new Date(year, month, 0).getDate()).padStart(2, '0')}`
}

export const ym = (y: number, m: number) => `${y}-${String(m).padStart(2, '0')}`

export const monthName = (s: string) => { const [y, m] = s.split('-').map(Number); return `${MONTHS[m - 1]} ${y}` }
