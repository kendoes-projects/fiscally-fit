import { createContext, useContext } from 'react'
import { api } from '../../api'
import { money } from '../../format'

export interface LoanRow {
  id: number; account_id: number; name: string; loan_type: string | null; status: string | null; rate: number
  principal: number; interest: number; balance: number; daily_interest: number; payment: number
  next_due: string | null; position: number
  statement: { date: string; principal: number; interest: number; next_due: string | null }
}

export interface PaymentRow {
  id: number; account_id: number; date: string; amount: number; source: 'bank' | 'manual'; note: string | null
  ignored: boolean; counted: boolean; interest: number | null; principal: number | null
  split: { name: string; interest: number; principal: number }[]
}

export interface Lump { date: string; amount: number; note: string }

export interface PlanSettings {
  extra: number; strategy: 'avalanche' | 'snowball' | 'custom'; order: number[]; rollover: boolean; lumps: Lump[]
  target: string | null; discount: { enabled: boolean; pct: number; until: string; after_pct: number }
}

export interface Overview {
  today: string; kind: 'student' | 'auto'; days_year: number
  other_accounts: { id: number; name: string; balance: number; bank: boolean }[]
  accounts: { id: number; name: string; match: string; statement_date: string | null }[]
  loans: LoanRow[]
  totals: {
    principal: number; interest: number; balance: number; daily_interest: number; monthly_interest: number
    yearly_interest: number; rate: number | null; payment: number; next_due: string | null; due_next: number
  }
  payments: PaymentRow[]
  plan: PlanSettings
}

export interface Summary { months: number | null; payoff: string | null; total_interest: number; total_paid: number; first_payment: string }

export interface ScheduleRow { date: string; payment: number; interest: number; principal: number; accrued: number; lump: number; balance: number; paid_off: string[] }

export interface PlanResult {
  plan: PlanSettings; needed_extra: number | null; required: number
  baseline: Summary | null; result: Summary | null; saved_interest: number; months_sooner: number | null
  rows: ScheduleRow[]; series: { label: string; standard: number; plan: number }[]
  loans: { id: number; name: string; rate: number; balance: number; standard: string | null; plan: string | null }[]
}

export interface Parsed { servicer: string | null; as_of: string | null; loans: Record<string, unknown>[] }

export type Kind = 'student' | 'auto'

export const KINDS = {
  student: { base: '/api/student-' + 'loans', title: 'Student loans', defaultType: 'Direct Unsub', match: '',
    matchHint: 'words in your bank’s payment line, e.g. "nelnet, dept education"', servicer: 'Student loans' },
  auto: { base: '/api/auto-loans', title: 'Auto loan', defaultType: 'Auto', match: '',
    matchHint: 'words in your bank’s payment line, e.g. "auto loan pmt"', servicer: 'Car loan' },
}

export const KindCtx = createContext(KINDS.student)

export const useKind = () => useContext(KindCtx)

export const monthName = (ym: string | null) => {
  if (!ym) return '—'
  const [y, m] = ym.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })
}

export const span = (n: number | null) => {
  if (n === null) return '—'
  const y = Math.floor(n / 12), m = n % 12
  return [y ? `${y} yr` : '', m ? `${m} mo` : ''].filter(Boolean).join(' ') || '0 mo'
}

export const STRATEGY: [PlanSettings['strategy'], string, string][] = [
  ['avalanche', 'Highest rate first', 'Saves the most interest'],
  ['snowball', 'Smallest balance first', 'Clears loans off the list sooner'],
  ['custom', 'My own order', 'Pick which loan gets extra money first'],
]
