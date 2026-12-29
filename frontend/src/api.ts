export type Book = 'personal' | 'house'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, url: string, body?: unknown, background = false): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: background ? { 'X-Background': '1' } : {} }
  if (body instanceof FormData) {
    init.body = body
  } else if (body !== undefined) {
    init.body = JSON.stringify(body)
    ;(init.headers as Record<string, string>)['Content-Type'] = 'application/json'
  }
  const res = await fetch(url, init)
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* not json */
    }
    if (res.status === 401) window.dispatchEvent(new Event('ledger:unauthorized'))
    if (res.status === 423) window.dispatchEvent(new Event('ledger:locked'))
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(url: string, params?: Record<string, string | number | boolean | undefined | null>, background = false) => {
    const qs = params
      ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, String(v)])).toString()
      : ''
    return request<T>('GET', url + qs, undefined, background)
  },
  post: <T>(url: string, body?: unknown) => request<T>('POST', url, body ?? {}),
  patch: <T>(url: string, body: unknown) => request<T>('PATCH', url, body),
  put: <T>(url: string, body: unknown) => request<T>('PUT', url, body),
  del: <T>(url: string) => request<T>('DELETE', url),
}

export interface Account {
  id: number; name: string; display_name: string | null; label: string; institution: string | null
  book: Book | null; type: string; currency: string; balance: number; available_balance: number | null
  balance_date: string | null; is_manual: boolean; hidden: boolean; simplefin: boolean; plaid?: boolean
  interest_rate: number | null; original_principal: number | null; monthly_payment: number | null
  loans_tracked?: boolean; tax_type?: string | null
}
export interface Category { id: number; book: Book; name: string; kind: string; color: string; group: string | null }
export const GROUPS = ['Income', 'Housing', 'Food', 'Transport', 'Bills & Utilities', 'Shopping', 'Health', 'Fun', 'Financial', 'Other']
export interface Tx {
  id: number; account_id: number; account: string; book: Book; posted: string; amount: number
  description: string; payee: string; category_id: number | null; category: string | null
  category_color: string | null; category_kind: string | null; category_manual: boolean; pending: boolean
  notes: string | null; split: string; split_a_pct: number | null; contributor: string | null; source: string
  receipt_wanted: boolean; moved?: boolean; moved_from_house?: boolean; has_parts?: boolean; parent_id?: number | null; asset_id?: number | null
  same_payee?: number
}
export interface Rule {
  id: number; book: Book; match: string; pattern: string; account_id: number | null
  min_amount: number | null; max_amount: number | null; category_id: number | null; category: string | null
  split: string | null; contributor: string | null; priority: number
; move_house?: boolean; house_category?: string | null }
export interface CatAmount { name: string; color: string; amount: number; count?: number }
export interface Stats {
  start: string; end: string; period: string; spending: number; income: number; net: number
  median_daily_spend: number; average_daily_spend: number; median_transaction: number
  transaction_count: number; uncategorized: number; by_category: CatAmount[]
  top_merchants: { name: string; amount: number }[]
  previous: { spending: number; income: number; by_category: Record<string, number>; to_date?: number }
  savings_rate: number | null
  savings_trend?: { label: string; rate: number | null }[]
  joint_balance?: number; kept?: number
}
export interface SeriesPoint { label: string; start: string; spending: number; income: number }
export interface NetWorth {
  total: number; cash: number; investments: number; credit: number; loans: number
  series: { label: string; date: string; value: number | null }[]
}
export interface Loan {
  id: number; name: string; balance: number; interest_rate: number | null; monthly_payment: number | null
  original_principal: number | null; paid_pct: number | null; months_left: number | null; payoff: string | null
}
export interface People { a: string; b: string }
export interface HouseMonth {
  year: number; month: number; people: People; total: number; previous_total: number; shared_total: number
  share: { a: number; b: number }; contributed: { a: number; b: number; unassigned: number }
  owed: { a: number; b: number }
  bills: { name: string; category: string; color: string; amount: number; split: string; a: number; b: number; year_avg: number | null }[]
}
export interface HouseYear {
  year: number; people: People; total: number; person_totals: { a: number; b: number }
  month_totals: (number | null)[]
  rows: { category: string; color: string; months: (number | null)[]; total: number; average: number }[]
}
export interface Me { id: number; username: string; display_name: string; is_admin: boolean; house_access: boolean; house_slot: string | null; active: boolean ; two_step?: boolean }
export interface AuthStatus { setup_needed: boolean; logged_in: boolean; demo?: boolean; locked?: boolean; lock_minutes?: number; username: string | null; user: Me | null; people: People }
export interface SyncStatus {
  connected: boolean; plaid?: boolean; last_sync_at: string | null; sync_time: string; unassigned_accounts: number
  updated_at: string | null; needs_login: string[]
  last_status: { ok: boolean; error?: string; errors?: string[]; counts?: Record<string, number> } | null
}

export interface DupTx { id: number; posted: string; amount: number; payee: string; description: string; account: string | null; category: string | null; source: string }
export interface DupPair { confidence: 'likely' | 'possible'; reason: string; suggest_hide: number; a: DupTx; b: DupTx }
export interface ForecastMonth { month: string; label: string; spending: number; low: number; high: number; income?: number; savings?: number; cumulative_savings?: number; share_a?: number; share_b?: number }
export interface Forecast {
  book: Book; people: People; history_months: number; income_per_month: number | null; notes: string[]
  months: ForecastMonth[]; history: { month: string; label: string; spending: number; income: number }[]
  categories: { name: string; color: string; method: string; next: number; low: number; high: number; last_12_avg: number; last_year_same_month: number | null
    typical_miss?: number | null; average_miss?: number | null }[]
  learning?: { trained: string; seconds: number; months_of_history: number; tested_months: number; methods: Record<string, number>
    improvement_pct: number | null; typical_miss_total: number }
  expensive?: {
    months: { month: string; label: string; spending: number; low: number; high: number; vs_average: number; drivers: { category: string; above_usual: number }[] }[]
    top: string[]; average: number; seasonal: { month: string; pct: number; years: number }[]
  }
}
export interface BudgetLikely { projected: number; low: number; high: number; usual_by_now: number; forecast: number; share_usually_spent: number }
export type AIFeature = 'categorize' | 'ask' | 'review' | 'receipts'
export interface AISettings {
  url: string; model: string; enabled: boolean
  cloud: { provider: string; model: string; ready: boolean; routes: Record<AIFeature, 'local' | 'cloud'> }
  ready: Record<AIFeature, boolean>; available: boolean
}
/** Which model a feature uses by default, for "written by …" notes. */
export const aiModelFor = (ai: AISettings | null, f: AIFeature) =>
  ai ? (ai.cloud?.routes?.[f] === 'cloud' ? ai.cloud.model : ai.model) : ''

export interface Recurring {
  key: string; bill_id?: number; name: string; book: Book; category: string | null; amount: number; frequency: string
  next_due: string; days_until: number; last_date: string | null; last_amount: number | null; previous_amount: number | null
  increased: boolean; kind: 'bill' | 'subscription'; source: 'bank' | 'spreadsheet' | 'manual'; ended: boolean
  occurrences: number | null; yearly_cost: number
}
export interface CalItem { date: string; name: string; amount: number; kind: string; book: Book; key: string; past: boolean }
export interface InboxItem { id: number; title: string; body: string; link: string | null; kind: string; created_at: string | null; read: boolean }
export interface NotifySettings {
  ntfy_url: string; ntfy_topic: string; ntfy_token_set: boolean; app_url: string; notify_enabled: boolean
  digest_hour: number; large_charge: number; receipt_hour: number; receipt_min: number; receipt_categories: string
  notify_large: boolean; notify_anomaly?: boolean; notify_receipts: boolean; notify_digest: boolean; notify_settle: boolean; notify_sync: boolean
  notify_budget: boolean
  notify_wrap: boolean; wrap_day: number; wrap_hour: number
}
export interface VaultFileT { id: number; filename: string; content_type: string; size: number; url: string }
export interface VaultEntryT {
  id: number; kind: string; name: string; brand: string | null; model: string | null; serial: string | null
  purchased_on: string | null; expires_on: string | null; days_left: number | null; expiring: boolean; expired: boolean
  remind_days: number | null; odometer: number | null; odometer_date: string | null; notes: string | null; files: VaultFileT[]
}
export interface GoalT {
  id: number; name: string; target: number; current: number; left: number; pct: number; target_date: string | null
  months_left: number | null; needed_per_month: number | null; status: string; eta: string | null; account_id: number | null; account: string | null
}
export interface Debt { id: number; name: string; type: string; balance: number; apr: number | null; minimum: number; minimum_guessed: boolean }
export interface Plan { strategy: string; months: number | null; debt_free: string | null; total_interest: number; order: { id: number; name: string; paid_off: string | null }[] }
export interface ReceiptT {
  id: number; status: string; merchant: string | null; date: string | null; total: number | null
  items: { name: string; quantity: number; price: number | null }[]; error: string | null; note: string | null
  uploaded_at: string | null; processed_at: string | null; image_url: string
  transaction: { id: number; payee: string; amount: number; posted: string; account: string | null } | null
}

export interface BudgetT {
  id: number; book: Book; category_id: number | null; name: string; color: string; amount: number; spent: number
  left: number; pct: number; warn_pct: number; projected: number; state: 'ok' | 'watch' | 'near' | 'pace' | 'over'; days_left: number
; from_house?: number ; likely?: BudgetLikely | null; moved?: number; usual?: number }
export interface InviteT { id: number; kind: string; note: string | null; house_access: boolean; house_slot: string | null; path: string; expires_at: string; user_id: number | null }

export interface ReviewTx extends Tx { reviewed: boolean; cat_source: string | null; cat_confidence: number | null; shaky: boolean }
export interface WeekWrap {
  start: string; end: string; book: Book; spent: number; income: number; savings_rate: number | null; typical_week: number | null
  budgets: BudgetT[]; to_review: number; shaky: number
  large: { id: number; payee: string; amount: number; posted: string }[]
  new_subscriptions: { name: string; amount: number; frequency: string }[]
  price_increases: { name: string; amount: number; was: number | null }[]
  duplicates: number
}
export interface CashFlowT {
  start: string; end: string; income: number; spending: number; saved: number; savings_rate: number | null
  nodes: { name: string; color: string; kind: string }[]
  links: { source: number; target: number; value: number }[]
}
