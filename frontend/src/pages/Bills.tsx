import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react'
import { api, CalItem, Recurring } from '../api'
import { useApp } from '../App'
import { money, MONTHS, parseIso } from '../format'

const nice = (d: string) => parseIso(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
const when = (r: Recurring) => r.days_until < 0 ? `was due ${nice(r.next_due)}` : r.days_until === 0 ? 'due today'
  : r.days_until === 1 ? 'due tomorrow' : `due ${nice(r.next_due)} · in ${r.days_until} days`
const SOURCE: Record<string, string> = { bank: 'from the bank', spreadsheet: 'from the spreadsheet', manual: 'added by hand' }

export default function Bills() {
  const { book } = useApp()
  const [rows, setRows] = useState<Recurring[] | null>(null)
  const [tab, setTab] = useState<'upcoming' | 'calendar' | 'subs'>('upcoming')
  const [ym, setYm] = useState(() => { const d = new Date(); return { y: d.getFullYear(), m: d.getMonth() + 1 } })
  const [cal, setCal] = useState<CalItem[]>([])
  const [adding, setAdding] = useState(false)
  const [renaming, setRenaming] = useState<string | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get<Recurring[]>('/api/recurring', { book }).then(setRows).catch((e) => setError(e.message))
  }, [book])
  useEffect(load, [load])
  useEffect(() => {
    if (tab === 'calendar') api.get<CalItem[]>('/api/recurring/calendar', { year: ym.y, month: ym.m, book }).then(setCal)
  }, [tab, ym, book, rows])

  const label = async (r: Recurring, l: string | null, name?: string) => {
    await api.put('/api/recurring/label', { key: r.key, label: l, name })
    load()
  }
  const removeBill = async (r: Recurring) => { if (r.bill_id) { await api.del(`/api/bills/${r.bill_id}`); load() } }

  const active = rows?.filter((r) => !r.ended) ?? []
  const subs = active.filter((r) => r.kind === 'subscription')
  const upcoming = active.filter((r) => r.days_until <= 31)
  const monthlyTotal = active.reduce((t, r) => t + r.yearly_cost / 12, 0)
  const subsYear = subs.reduce((t, r) => t + r.yearly_cost, 0)

  return (
    <>
      <div className="toolbar">
        <h1>Bills &amp; subscriptions</h1>
        <div className="form">
          <div className="seg">
            <button className={tab === 'upcoming' ? 'on' : ''} onClick={() => setTab('upcoming')}>Upcoming</button>
            <button className={tab === 'calendar' ? 'on' : ''} onClick={() => setTab('calendar')}>Calendar</button>
            <button className={tab === 'subs' ? 'on' : ''} onClick={() => setTab('subs')}>Subscriptions ({subs.length})</button>
          </div>
          <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => setAdding(!adding)}>{adding ? 'Close' : '+ Add bill'}</button>
        </div>
      </div>
      <div className="small muted">Found automatically from repeating charges. Fix a name, mark something as a subscription, or hide what isn't really recurring.</div>
      {error && <div className="error">{error}</div>}
      {adding && <AddBill onDone={() => { setAdding(false); load() }} />}

      <div className="tiles">
        <div className="glass tile"><div className="label">Recurring each month</div><div className="value">{money(monthlyTotal)}</div><div className="sub">{active.length} bills &amp; subscriptions</div></div>
        <div className="glass tile"><div className="label">Due in the next 7 days</div><div className="value">{money(active.filter((r) => r.days_until >= 0 && r.days_until <= 7).reduce((t, r) => t + r.amount, 0))}</div>
          <div className="sub">{active.filter((r) => r.days_until >= 0 && r.days_until <= 7).length} payments</div></div>
        <div className="glass tile"><div className="label">Subscriptions per year</div><div className="value">{money(subsYear)}</div>
          <div className={'sub' + (subs.some((s) => s.increased) ? ' up' : '')}>{subs.some((s) => s.increased) ? `${subs.filter((s) => s.increased).length} went up recently` : 'No price increases spotted'}</div></div>
      </div>

      {tab === 'upcoming' && (
        <section className="glass card" style={{ padding: '6px 0' }}>
          {rows && upcoming.length === 0 && <div className="empty">Nothing due in the next month yet. Bills show up after they've repeated a few times.</div>}
          {upcoming.map((r) => <Row key={r.key} r={r} renaming={renaming === r.key} setRenaming={setRenaming} label={label} removeBill={removeBill} />)}
          {active.filter((r) => r.days_until > 31).length > 0 && <div className="tx muted small">Later: {active.filter((r) => r.days_until > 31).map((r) => `${r.name} (${nice(r.next_due)})`).join(', ')}</div>}
        </section>
      )}

      {tab === 'subs' && (
        <section className="glass card" style={{ padding: '6px 0' }}>
          {subs.length === 0 && <div className="empty">No subscriptions found yet. Mark any repeating charge as a subscription from Upcoming.</div>}
          {subs.map((r) => <Row key={r.key} r={r} renaming={renaming === r.key} setRenaming={setRenaming} label={label} removeBill={removeBill} showYear />)}
        </section>
      )}

      {tab === 'calendar' && <Calendar ym={ym} setYm={setYm} items={cal} />}

      {rows && rows.some((r) => r.ended) && (
        <details className="glass card"><summary className="small muted">Stopped recently ({rows.filter((r) => r.ended).length})</summary>
          {rows.filter((r) => r.ended).map((r) => <div key={r.key} className="small muted">{r.name} · last {r.last_date ? nice(r.last_date) : ''} · {money(r.last_amount)}</div>)}
        </details>
      )}
    </>
  )
}

function Row({ r, renaming, setRenaming, label, removeBill, showYear }: {
  r: Recurring; renaming: boolean; setRenaming: (k: string | null) => void
  label: (r: Recurring, l: string | null, name?: string) => void; removeBill: (r: Recurring) => void; showYear?: boolean
}) {
  const [name, setName] = useState(r.name)
  return (
    <div className="tx">
      <div className="date">{nice(r.next_due)}</div>
      <div className="who">
        {renaming ? (
          <form className="form" onSubmit={(e) => { e.preventDefault(); label(r, r.kind, name); setRenaming(null) }}>
            <input value={name} onChange={(e) => setName(e.target.value)} aria-label="Name" style={{ minHeight: 32 }} /><button className="btn small">Save</button>
          </form>
        ) : <div className="name">{r.name} {r.kind === 'subscription' && <span className="tag">subscription</span>} {r.increased && <span className="tag tag-warn">price went up</span>}</div>}
        <div className={'raw ' + (r.days_until < 0 ? 'up' : r.days_until <= 3 ? 'warn-text' : '')}>
          {when(r)} · {r.frequency} · {SOURCE[r.source]}{r.increased && r.previous_amount ? ` · was ${money(r.previous_amount)}` : ''}{showYear ? ` · ${money(r.yearly_cost)} a year` : ''}
        </div>
      </div>
      <div className="ctl">
        {r.source === 'manual' && r.bill_id
          ? <button className="btn plain small" onClick={() => removeBill(r)}>Remove</button>
          : <>
            <select aria-label="What is this" value={r.kind} onChange={(e) => label(r, e.target.value)} style={{ minHeight: 32 }}>
              <option value="bill">Bill</option><option value="subscription">Subscription</option><option value="ignore">Not recurring — hide</option></select>
            <button className="btn plain small" onClick={() => setRenaming(renaming ? null : r.key)}>Rename</button>
          </>}
      </div>
      <div className="amt">{money(r.amount)}</div>
    </div>
  )
}

function Calendar({ ym, setYm, items }: { ym: { y: number; m: number }; setYm: (v: { y: number; m: number }) => void; items: CalItem[] }) {
  const first = new Date(ym.y, ym.m - 1, 1)
  const days = new Date(ym.y, ym.m, 0).getDate()
  const lead = (first.getDay() + 6) % 7  // weeks start Monday
  const byDay = useMemo(() => {
    const m: Record<number, CalItem[]> = {}
    for (const it of items) (m[parseIso(it.date).getDate()] ||= []).push(it)
    return m
  }, [items])
  const today = new Date()
  const move = (d: number) => { const n = new Date(ym.y, ym.m - 1 + d, 1); setYm({ y: n.getFullYear(), m: n.getMonth() + 1 }) }
  return (
    <section className="glass card">
      <div className="toolbar">
        <h2>{MONTHS[ym.m - 1]} {ym.y} · {money(items.reduce((t, i) => t + i.amount, 0))}</h2>
        <div className="pill-nav"><button aria-label="Previous month" onClick={() => move(-1)}>‹</button><button aria-label="Next month" onClick={() => move(1)}>›</button></div>
      </div>
      <div className="cal">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} className="cal-h">{d}</div>)}
        {Array.from({ length: lead }).map((_, i) => <div key={'x' + i} />)}
        {Array.from({ length: days }).map((_, i) => {
          const d = i + 1
          const isToday = today.getFullYear() === ym.y && today.getMonth() + 1 === ym.m && today.getDate() === d
          return (
            <div key={d} className={'cal-d' + (isToday ? ' today' : '')}>
              <div className="cal-n">{d}</div>
              {(byDay[d] || []).map((it) => (
                <div key={it.key + it.date} className={'cal-i ' + (it.kind === 'subscription' ? 'sub' : '') + (it.past ? ' past' : '')} title={`${it.name} ${money(it.amount)}`}>
                  {it.name} <b>{money(it.amount)}</b>
                </div>
              ))}
            </div>
          )
        })}
      </div>
    </section>
  )
}

function AddBill({ onDone }: { onDone: () => void }) {
  const { book } = useApp()
  const [f, setF] = useState({ name: '', amount: '', day: '1', every: '1', start: '', sub: false })
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.post('/api/bills', { name: f.name, amount: f.amount, book, day_of_month: Number(f.day), every_months: Number(f.every),
        start_month: f.start ? f.start + '-01' : null, is_subscription: f.sub })
      onDone()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="glass card" onSubmit={submit}>
      <h2>Add a bill the bank doesn't show</h2>
      <div className="form">
        <label className="field">Name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></label>
        <label className="field">Amount<input type="number" step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required style={{ width: 110 }} /></label>
        <label className="field">Day of month<input type="number" min={1} max={31} value={f.day} onChange={(e) => setF({ ...f, day: e.target.value })} style={{ width: 90 }} /></label>
        <label className="field">How often<select value={f.every} onChange={(e) => setF({ ...f, every: e.target.value })}>
          <option value="1">Monthly</option><option value="3">Every 3 months</option><option value="6">Every 6 months</option><option value="12">Yearly</option></select></label>
        <label className="field">First month<input type="month" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
        <label className="field">Subscription?<select value={f.sub ? 'y' : 'n'} onChange={(e) => setF({ ...f, sub: e.target.value === 'y' })}><option value="n">No</option><option value="y">Yes</option></select></label>
        <button className="btn">Add</button>
      </div>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
