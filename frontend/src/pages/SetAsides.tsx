import { FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../App'
import { money, money0 } from '../format'

interface Item {
  id: number; name: string; yearly: number; due_month: number | null; due: string; months_left: number | null; monthly: number
  plain_monthly: number; saved: number; how: string; spent_this_year: number; started: string; category_id: number | null
  category: string | null; account_id: number | null; account: string | null; on_track: boolean; pct: number; too_close: boolean
}
interface Sugg { name: string; yearly: number; due_month: number | null; category_id: number | null; category: string | null; why: string }
interface Data {
  items: Item[]; monthly_total: number; yearly_total: number; ahead: { month: string; items: { name: string; amount: number }[]; total: number }[]
  suggestions: Sugg[]; categories: { id: number; name: string }[]; accounts: { id: number; name: string; balance: number }[]
}
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/** Yearly costs, set aside a little each month so the big months don't sting. */
export default function SetAsides() {
  const { book } = useApp()
  const [d, setD] = useState<Data | null>(null)
  const [editing, setEditing] = useState<Partial<Item> | null>(null)
  const [error, setError] = useState('')
  const load = () => api.get<Data>('/api/set-asides', { book }).then(setD).catch((e) => setError((e as Error).message))
  useEffect(() => { load() }, [book]) // eslint-disable-line react-hooks/exhaustive-deps
  const call = async (p: Promise<Data>) => { try { setD(await p); setEditing(null) } catch (e) { setError((e as Error).message) } }
  const save = (e: FormEvent) => {
    e.preventDefault()
    if (!editing) return
    const body = { name: editing.name, yearly: editing.yearly, due_month: editing.due_month || null, category_id: editing.category_id || null,
      account_id: editing.account_id || null, ...(editing.id ? {} : { saved_at_start: editing.saved || 0 }) }
    call(editing.id ? api.put<Data>(`/api/set-asides/${editing.id}?book=${book}`, body) : api.post<Data>(`/api/set-asides?book=${book}`, body))
  }

  if (!d) return <><h1>Set-asides</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const maxMonth = Math.max(1, ...d.ahead.map((a) => a.total))
  return (
    <>
      <div className="toolbar"><h1>Set-asides</h1>
        <button className="btn" onClick={() => setEditing({ name: '', yearly: 0, due_month: null })}>+ Add a yearly cost</button></div>
      <div className="small muted">Costs that come once or twice a year (gifts, travel, car insurance, registration) saved up a little each month,
        so the month they land doesn't hurt. Link one to its category so spending comes out of it, or to a savings account like Vacation Money to use its real balance.</div>
      {error && <div className="error">{error}</div>}

      {d.items.length > 0 && (
        <div className="tiles">
          <div className="glass tile hero"><span className="label">Set aside each month</span><span className="value">{money(d.monthly_total)}</span>
            <span className="sub">for {d.items.length} yearly cost{d.items.length === 1 ? '' : 's'} · {money0(d.yearly_total)} a year</span></div>
          <div className="glass tile"><span className="label">On track</span><span className="value">{d.items.filter((i) => i.on_track).length} of {d.items.length}</span>
            <span className="sub">ready by the time they're due</span></div>
        </div>
      )}

      {editing && (
        <form className="glass card form" onSubmit={save}>
          <b style={{ width: '100%' }}>{editing.id ? `Edit ${editing.name}` : 'Add a yearly cost'}</b>
          <label className="field">Name<input value={editing.name || ''} onChange={(e) => setEditing({ ...editing, name: e.target.value })} required placeholder="e.g. Car registration" /></label>
          <label className="field">Per year<input type="number" min={0} step={10} value={editing.yearly || ''} onChange={(e) => setEditing({ ...editing, yearly: Number(e.target.value) })} required style={{ width: 120 }} /></label>
          <label className="field">Usually spent in
            <select value={editing.due_month || ''} onChange={(e) => setEditing({ ...editing, due_month: Number(e.target.value) || null })}>
              <option value="">Through the year</option>{MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></label>
          <label className="field">Spending comes from
            <select value={editing.category_id || ''} onChange={(e) => setEditing({ ...editing, category_id: Number(e.target.value) || null })}>
              <option value="">No category</option>{d.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
          <label className="field">Kept in
            <select value={editing.account_id || ''} onChange={(e) => setEditing({ ...editing, account_id: Number(e.target.value) || null })}>
              <option value="">Just on paper</option>{d.accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({money0(a.balance)})</option>)}</select></label>
          {!editing.id && !editing.account_id && <label className="field">Already set aside<input type="number" min={0} step={10} value={editing.saved || ''}
            onChange={(e) => setEditing({ ...editing, saved: Number(e.target.value) })} style={{ width: 120 }} /></label>}
          <button className="btn">Save</button><button type="button" className="btn plain" onClick={() => setEditing(null)}>Cancel</button>
        </form>
      )}

      {d.items.length > 0 && <>
        <div className="sa-grid">
          {d.items.map((i) => (
            <section key={i.id} className="glass card sa-card">
              <div className="toolbar"><h2>{i.name}</h2><span className={'small ' + (i.on_track ? 'good' : 'up')}>{i.on_track ? 'On track' : 'Behind'}</span></div>
              <div className="sa-amt"><b>{money(i.monthly)}</b><span className="small muted"> / month</span></div>
              <div className="bar"><div style={{ width: `${i.pct}%`, background: i.on_track ? 'var(--green)' : 'var(--orange)' }} /></div>
              <div className="small muted">{money0(i.saved)} of {money0(i.yearly)} · {i.how}
                <br />{i.due_month ? `Due ${i.due}${i.months_left ? ` · ${i.months_left} month${i.months_left === 1 ? '' : 's'} to go` : ''}` : 'Spread through the year'}
                {i.category ? ` · spent ${money0(i.spent_this_year)} in ${i.category} this year` : ''}
                {i.monthly > i.plain_monthly + 0.5 ? <><br />More than {money0(i.plain_monthly)}/month because there's catching up to do.</> : null}</div>
              {i.too_close && <div className="small">Too close to save for this time?{' '}
                <button className="linklike" onClick={() => call(api.put<Data>(`/api/set-asides/${i.id}?book=${book}`, { next_cycle: true }))}>Save for next year's instead</button></div>}
              <div className="form">
                <button className="btn plain small" onClick={() => setEditing(i)}>Edit</button>
                <button className="btn plain small" onClick={() => confirm(`Remove ${i.name}?`) && call(api.del<Data>(`/api/set-asides/${i.id}?book=${book}`))}>Remove</button>
              </div>
            </section>
          ))}
        </div>

        <section className="glass card">
          <div className="toolbar"><h2>When the money gets spent</h2><span className="small muted">next 12 months</span></div>
          <div className="exp-months">
            {d.ahead.map((a) => (
              <div key={a.month} className={'exp-month' + (a.total ? ' top' : '')} title={a.items.map((x) => `${x.name} ${money0(x.amount)}`).join(', ')}>
                <div className="exp-bar"><i style={{ height: `${(a.total / maxMonth) * 100}%` }} /></div>
                <span className="small">{a.month.slice(0, 3)}</span>
              </div>
            ))}
          </div>
          <div className="small muted">{d.ahead.filter((a) => a.total).map((a) => `${a.month}: ${a.items.map((x) => x.name).join(', ')}`).join(' · ') || 'Add a usual month to a yearly cost to see it here.'}
            {' '}See your <Link to="/forecast">Forecast</Link> for the most expensive months overall.</div>
        </section>
      </>}

      {d.suggestions.length > 0 && (
        <section className="glass card">
          <h2>Ideas from your plan and history</h2>
          <div className="list">
            {d.suggestions.map((s) => (
              <div key={s.name} className="item">
                <span className="smart-who"><b>{s.name} · {money0(s.yearly)}/year{s.due_month ? `, usually ${MONTHS[s.due_month - 1]}` : ''}</b>
                  <span className="small muted">{s.why}</span></span>
                <button className="btn small" onClick={() => call(api.post<Data>(`/api/set-asides?book=${book}`, { name: s.name, yearly: s.yearly, due_month: s.due_month, category_id: s.category_id }))}>Add</button>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  )
}
