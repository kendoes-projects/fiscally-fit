import PhoneMenu from '../components/PhoneMenu'
import { Link, useNavigate } from 'react-router-dom'
import { ChangeEvent, FormEvent, useCallback, useEffect, useState, MouseEvent } from 'react'
import { api, BudgetT } from '../api'
import { useApp } from '../App'
import { money, money0, budgetLink } from '../format'
import BudgetHistory from './BudgetHistory'
import BreathingRoom from './BreathingRoom'

const STATE: Record<string, [string, string]> = {
  ok: ['On track', 'good'], pace: ['On pace to go over', 'warn-text'], watch: ['Usually goes over', 'warn-text'], near: ['Getting close', 'warn-text'], over: ['Over budget', 'up'],
}
interface PlanLine { label: string; amount: number; map: string }
interface Stage {
  id?: string; name: string; starts: string | null; source?: string; income: number; lines: PlanLine[]
  state?: 'past' | 'active' | 'upcoming'; budgeted?: number; totals?: { category_id: number; name: string; amount: number }[]
}
interface PlanSummary { stages: Stage[]; active: string | null; categories: { id: number; name: string }[] }
const ym = (s: string | null) => {
  if (!s) return '—'
  const [y, m] = s.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
}

const BAR: Record<string, string> = { ok: 'var(--green)', watch: 'var(--green)', pace: 'var(--orange)', near: 'var(--orange)', over: 'var(--red)' }

export default function Budgets() {
  const { book, categories } = useApp()
  const [rows, setRows] = useState<BudgetT[] | null>(null)
  const [adding, setAdding] = useState(false)
  const [importing, setImporting] = useState(false)
  const [plan, setPlan] = useState<PlanSummary | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [view, setView] = useState<'now' | 'history'>(() => (localStorage.getItem('ledger.budgetView') === 'history' ? 'history' : 'now'))
  const pickView = (v: 'now' | 'history') => { setView(v); try { localStorage.setItem('ledger.budgetView', v) } catch { /* ignore */ } }
  const load = useCallback(() => { api.get<BudgetT[]>('/api/budgets', { book }).then(setRows).catch((e) => setError(e.message)) }, [book])
  useEffect(load, [load])
  const loadPlan = useCallback(() => { if (book === 'personal') api.get<PlanSummary>('/api/budget-plan').then(setPlan).catch(() => {}) }, [book])
  useEffect(loadPlan, [loadPlan])

  const total = rows?.find((r) => r.category_id === null)
  const cats = rows?.filter((r) => r.category_id !== null) ?? []
  const used = new Set(cats.map((r) => r.category_id))
  const remove = async (r: BudgetT) => { if (confirm(`Delete the ${r.name} budget?`)) { await api.del(`/api/budgets/${r.id}`); load() } }

  return (
    <>
      <div className="toolbar">
        <h1>Budgets</h1>
        <div className="form">
          <div className="seg" role="tablist" aria-label="Budgets view">
            <button role="tab" aria-selected={view === 'now'} className={view === 'now' ? 'on' : ''} onClick={() => pickView('now')}>This month</button>
            <button role="tab" aria-selected={view === 'history'} className={view === 'history' ? 'on' : ''} onClick={() => pickView('history')}>Month by month</button>
          </div>
          <PhoneMenu label="Add / import">
            {book === 'personal' && <button className={'btn ' + (importing ? 'plain' : 'dashed')} onClick={() => { setImporting(!importing); setAdding(false) }}>
              {importing ? 'Close' : plan?.stages.length ? 'Update budget plan' : 'Import a budget plan'}</button>}
            <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => { setAdding(!adding); setImporting(false) }}>{adding ? 'Close' : '+ Add budget'}</button>
          </PhoneMenu>
        </div>
      </div>
      <div className="small muted">
        Monthly limits{book === 'house' ? ' shared with everyone on the House side' : ', private to you'}. You'll get a notification when you reach the warning level,
        if you're on pace to go over, and if you go over — once each per month.
      </div>
      {error && <div className="error">{error}</div>}
      {view === 'history' && !adding && !importing ? <BudgetHistory book={book} /> : <>
      {importing && <PlanImport onDone={(p) => { setPlan(p); setImporting(false); load() }} />}
      {book === 'personal' && plan && plan.stages.length > 0 && !importing && <PlanCard plan={plan} onChange={(p) => { setPlan(p); load() }} />}
      {rows && rows.length > 0 && !adding && !importing && <BreathingRoom rows={rows} book={book} onChanged={load} />}
      {book === 'personal' && <HouseShareCard onChange={load} />}
      {adding && <BudgetForm used={used} hasTotal={!!total} onDone={() => { setAdding(false); load() }} />}
      {rows && rows.length === 0 && !adding && <div className="glass card empty">No budgets yet. Start with the categories that tend to run over, like dining or shopping.</div>}
      {total && <BudgetCard r={total} big editing={editing === total.id} setEditing={setEditing} onSaved={load} onRemove={() => remove(total)} />}
      <div className="item-grid wide">
        {cats.map((r) => <BudgetCard key={r.id} r={r} editing={editing === r.id} setEditing={setEditing} onSaved={load} onRemove={() => remove(r)} />)}
      </div>
      {categories.length > 0 && cats.length > 0 && (
        <div className="small muted">Not budgeted yet: {categories.filter((c) => c.kind === 'expense' && !used.has(c.id)).map((c) => c.name).slice(0, 12).join(', ')}</div>
      )}
      </>}
    </>
  )
}

function BudgetCard({ r, big, editing, setEditing, onSaved, onRemove }: {
  r: BudgetT; big?: boolean; editing: boolean; setEditing: (id: number | null) => void; onSaved: () => void; onRemove: () => void
}) {
  const [amount, setAmount] = useState(String(r.amount))
  const [warn, setWarn] = useState(String(r.warn_pct))
  const save = async (e: FormEvent) => {
    e.preventDefault()
    await api.patch(`/api/budgets/${r.id}`, { amount, warn_pct: Number(warn) })
    setEditing(null)
    onSaved()
  }
  const nav = useNavigate()
  const open = (e: MouseEvent) => {
    if (editing || (e.target as HTMLElement).closest('button, a, input, select, form')) return
    nav(budgetLink(r))
  }
  return (
    <section className={'glass card' + (editing ? '' : ' budget-card')} onClick={open} title={editing ? undefined : `See ${r.name} transactions this month`}>
      <div className="toolbar">
        <h2><Link to={budgetLink(r)} className="budget-title"><span className="dot" style={{ background: r.color }} />{r.name}</Link></h2>
        <span className={'small ' + STATE[r.state][1]}>{STATE[r.state][0]}</span>
      </div>
      <div style={{ fontSize: big ? 30 : 24, fontWeight: 700 }}>{money0(r.spent)} <span className="muted small">of {money0(r.amount)}</span></div>
      <div className="bar" style={{ position: 'relative' }}>
        <div style={{ width: `${Math.min(100, r.pct)}%`, background: BAR[r.state] }} />
        <span aria-hidden="true" style={{ position: 'absolute', left: `${r.warn_pct}%`, top: -3, bottom: -3, width: 2, background: 'var(--text2)', opacity: 0.6 }} />
      </div>
      <div className="small muted">
        {r.left >= 0 ? `${money(r.left)} left` : `${money(-r.left)} over`} · {r.days_left} day{r.days_left === 1 ? '' : 's'} to go
        {r.likely && r.days_left > 0
          ? <><br />Likely to end the month at {money0(r.likely.low)}–{money0(r.likely.high)}
            {r.likely.usual_by_now > 0 ? ` · by today you usually spend ${money0(r.likely.usual_by_now)}` : ''}</>
          : r.state !== 'over' && r.projected > r.amount ? ` · heading for about ${money0(r.projected)}` : ''}
        {r.state === 'watch' && r.usual ? <><br />A usual month here is about {money0(r.usual)}</> : null}
        {r.moved ? <><br />{r.moved > 0 ? `${money0(r.moved)} moved in` : `${money0(-r.moved)} moved out`} this month</> : null}
        {r.from_house ? <><br />Includes {money(r.from_house)}, your share of House spending</> : null}
      </div>
      {editing ? (
        <form className="form" onSubmit={save}>
          <label className="field">Monthly limit<input type="number" step="1" min="1" value={amount} onChange={(e) => setAmount(e.target.value)} style={{ width: 120 }} /></label>
          <label className="field">Warn me at %<input type="number" min="10" max="99" value={warn} onChange={(e) => setWarn(e.target.value)} style={{ width: 90 }} /></label>
          <button className="btn small">Save</button><button type="button" className="btn plain small" onClick={() => setEditing(null)}>Cancel</button>
          <button type="button" className="btn danger small" onClick={onRemove}>Delete</button>
        </form>
      ) : <button className="btn plain small" style={{ alignSelf: 'flex-start' }} onClick={() => setEditing(r.id)}>Edit</button>}
    </section>
  )
}

function BudgetForm({ used, hasTotal, onDone }: { used: Set<number | null>; hasTotal: boolean; onDone: () => void }) {
  const { book, categories } = useApp()
  const [cat, setCat] = useState('')
  const [amount, setAmount] = useState('')
  const [warn, setWarn] = useState('80')
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.post('/api/budgets', { book, category_id: cat && cat !== 'all' ? Number(cat) : null, all_spending: cat === 'all', amount, warn_pct: Number(warn) })
      onDone()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="glass card form" onSubmit={submit}>
      <label className="field">For<select value={cat} onChange={(e) => setCat(e.target.value)} required>
        <option value="">Choose…</option>
        {!hasTotal && <option value="all">All spending</option>}
        {categories.filter((c) => c.kind === 'expense' && !used.has(c.id)).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select></label>
      <label className="field">Monthly limit<input type="number" min="1" step="1" value={amount} onChange={(e) => setAmount(e.target.value)} required style={{ width: 130 }} /></label>
      <label className="field">Warn me at %<input type="number" min="10" max="99" value={warn} onChange={(e) => setWarn(e.target.value)} style={{ width: 90 }} /></label>
      <button className="btn">Add budget</button>
      {error && <div className="error">{error}</div>}
    </form>
  )
}

function PlanCard({ plan, onChange }: { plan: PlanSummary; onChange: (p: PlanSummary) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  const stop = async () => {
    if (confirm('Stop following this plan? Your budgets stay as they are now, but won\'t switch on future start dates.')) onChange(await api.del<PlanSummary>('/api/budget-plan'))
  }
  const next = plan.stages.find((s) => s.state === 'upcoming')
  return (
    <section className="glass card">
      <div className="toolbar">
        <h2>Budget plan</h2>
        <span className="small muted">{plan.stages[0]?.source ?? 'Imported'}{next ? ` · switches to ${next.name} automatically in ${ym(next.starts)}` : ''}</span>
      </div>
      <div className="stages">
        {plan.stages.map((st) => (
          <button key={st.id} type="button" className={`stage ${st.state}`} onClick={() => setOpen(open === st.id ? null : st.id!)} aria-expanded={open === st.id}>
            <span className="stage-when">{st.state === 'active' ? 'Now' : st.state === 'upcoming' ? 'Next' : 'Done'} · from {ym(st.starts)}</span>
            <span className="stage-name">{st.name}</span>
            <span className="small">{money0(st.budgeted ?? 0)} budgeted{st.income ? ` of ${money0(st.income)} income` : ''}</span>
          </button>
        ))}
      </div>
      {open && (() => {
        const st = plan.stages.find((x) => x.id === open)!
        return (
          <div className="scroll"><table>
            <thead><tr><th>{st.name}</th><th className="num">Per month</th></tr></thead>
            <tbody>{(st.totals ?? []).map((t) => <tr key={t.category_id}><td>{t.name}</td><td className="num">{money(t.amount)}</td></tr>)}
              <tr className="sum"><td>Total</td><td className="num">{money(st.budgeted ?? 0)}</td></tr></tbody>
          </table></div>
        )
      })()}
      <div className="form"><button className="btn danger small" onClick={stop}>Stop following this plan</button>
        <span className="small muted">You can still edit any budget below. The next stage will set its own amounts when it starts.</span></div>
    </section>
  )
}

function PlanImport({ onDone }: { onDone: (p: PlanSummary) => void }) {
  const [stages, setStages] = useState<Stage[] | null>(null)
  const [cats, setCats] = useState<{ id: number; name: string }[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const read = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    if (!files.length) return
    setBusy(true); setError('')
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    try {
      const r = await api.post<{ stages: Stage[]; categories: { id: number; name: string }[] }>('/api/budget-plan/read', fd)
      setStages(r.stages); setCats(r.categories)
    } catch (err) { setError((err as Error).message) }
    setBusy(false); e.target.value = ''
  }
  const byHand = async () => {
    setBusy(true); setError('')
    try {
      const r = await api.get<{ stages: Stage[]; categories: { id: number; name: string }[] }>('/api/budget-plan/blank')
      setStages(r.stages); setCats(r.categories)
    } catch (err) { setError((err as Error).message) }
    setBusy(false)
  }
  const setStage = (i: number, patch: Partial<Stage>) => setStages((ss) => ss!.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const setLine = (i: number, k: number, patch: Partial<PlanLine>) =>
    setStages((ss) => ss!.map((s, j) => (j === i ? { ...s, lines: s.lines.map((l, n) => (n === k ? { ...l, ...patch } : l)) } : s)))
  const save = async () => {
    setBusy(true); setError('')
    try { onDone(await api.put<PlanSummary>('/api/budget-plan', { stages })) } catch (err) { setError((err as Error).message) }
    setBusy(false)
  }
  const today = new Date().toISOString().slice(0, 7)
  const active = stages ? [...stages].filter((s) => s.starts && s.starts <= today).sort((a, b) => (a.starts! < b.starts! ? 1 : -1))[0] : undefined
  return (
    <section className="glass card">
      <h2>Import a budget plan</h2>
      <div className="small muted">A plan is a set of monthly amounts that takes over your budgets in the month it starts. You can line
        up several stages (say, "Pay off the car" from June, then "After the car" from next March) and each one switches over on its own.</div>
      <details className="plan-help">
        <summary>What can I import?</summary>
        <ul className="small">
          <li><b>A spreadsheet saved as CSV</b> (from Excel, Google Sheets, Numbers or any budgeting app). It needs two columns:
            <code>line</code> (what the money is for) and <code>monthly</code> (the amount per month). Two optional columns,
            <code>plan</code> and <code>starts</code> (like <code>2026-06</code>), put several stages in one file.
            Without them, each file is one stage, and a month in the file name (like "Budget June 2026.csv") sets when it starts.</li>
          <li><b>A budget PDF from an Edward Jones financial advisor</b>, if you have one. This is the only PDF layout it reads.</li>
          <li><b>Nothing at all</b>: start by hand and type an amount for each of your categories.</li>
        </ul>
        <div className="small muted">After reading, you choose which of your categories each line counts toward. Income and savings lines start as "Don't budget".</div>
      </details>
      <div className="form">
        <label className="btn plain" style={{ display: 'inline-flex', alignItems: 'center' }}>{busy && !stages ? 'Reading…' : stages ? 'Choose different files' : 'Choose CSV or PDF files'}
          <input type="file" accept=".csv,.tsv,.txt,text/csv,application/pdf,.pdf" multiple onChange={read} hidden /></label>
        <a className="btn plain" href="/api/budget-plan/template.csv" download>Download the CSV template</a>
        <button className="btn plain" onClick={byHand} disabled={busy}>Start by hand</button>
      </div>
      {error && <div className="error">{error}</div>}
      {stages && stages.map((st, i) => {
        const budgeted = st.lines.filter((l) => l.map !== 'skip').reduce((n, l) => n + (Number(l.amount) || 0), 0)
        return (
          <div key={i} className={`sub-card plan-stage${active === st ? ' now' : ''}`}>
            <div className="form">
              <label className="field">Plan<input value={st.name} onChange={(e) => setStage(i, { name: e.target.value })} style={{ width: 280 }} /></label>
              <label className="field">Starts<input type="month" value={st.starts ?? ''} onChange={(e) => setStage(i, { starts: e.target.value })} required /></label>
              {active === st && <span className="tag">in effect now</span>}
              <span className="small muted" style={{ paddingBottom: 10 }}>{money0(budgeted)} budgeted{st.income ? ` of ${money0(st.income)} income` : ''}</span>
            </div>
            <div className="scroll"><table>
              <thead><tr><th>Line</th><th className="num">Per month</th><th>Budget it as</th></tr></thead>
              <tbody>{st.lines.map((l, k) => {
                const isNew = l.map.startsWith('new:')
                return (
                  <tr key={k} className={l.map === 'skip' ? 'muted' : ''}>
                    <td>{l.label}</td>
                    <td className="num"><input type="number" min={0} step="1" value={l.amount} aria-label={`${l.label} per month`}
                      onChange={(e) => setLine(i, k, { amount: Number(e.target.value) })} style={{ width: 96, minHeight: 32, textAlign: 'right' }} /></td>
                    <td><div className="form" style={{ gap: 6, flexWrap: 'nowrap' }}>
                      <select aria-label={`Budget ${l.label} as`} value={isNew ? 'new' : l.map} style={{ minHeight: 32 }}
                        onChange={(e) => setLine(i, k, { map: e.target.value === 'new' ? `new:${l.label.split('/')[0]}` : e.target.value })}>
                        <option value="skip">Don't budget</option>
                        {cats.map((c) => <option key={c.id} value={`cat:${c.id}`}>{c.name}</option>)}
                        <option value="new">New category…</option>
                      </select>
                      {isNew && <input aria-label="New category name" value={l.map.slice(4)} onChange={(e) => setLine(i, k, { map: `new:${e.target.value}` })} style={{ width: 130, minHeight: 32 }} />}
                    </div></td>
                  </tr>
                )
              })}</tbody>
            </table></div>
          </div>
        )
      })}
      {stages && <>
        <div className="small muted">Lines going to the same category are added together. Savings, the card paydown and income aren't budgets, so they start as "Don't budget". Change anything you like.</div>
        <div className="form"><button className="btn" onClick={save} disabled={busy}>{busy ? 'Saving…' : 'Use this plan'}</button>
          <button className="btn plain" onClick={() => setStages(null)}>Cancel</button></div>
      </>}
    </section>
  )
}

interface HouseShare {
  enabled: boolean; map: Record<string, number | null>; skip_category_id: number | null; slot: string | null; house_access: boolean
  house_categories: { id: number; name: string }[]; personal_categories: { id: number; name: string; kind: string }[]
  this_month: { category: string; amount: number }[]
}

/** Count your half of what the House side spends (rent, utilities, food…) in your Personal budgets. */
function HouseShareCard({ onChange }: { onChange: () => void }) {
  const [hs, setHs] = useState<HouseShare | null>(null)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { api.get<HouseShare>('/api/budgets/house-share').then(setHs).catch(() => setHs(null)) }, [])
  if (!hs || !hs.house_access) return null
  const save = async (body: Record<string, unknown>) => {
    setError('')
    try { setHs(await api.post<HouseShare>('/api/budgets/house-share', body)); onChange() } catch (e) { setError((e as Error).message) }
  }
  const spend = hs.personal_categories.filter((c) => c.kind === 'expense')
  const total = hs.this_month.reduce((a, x) => a + x.amount, 0)
  return (
    <section className="glass card house-share">
      <div className="toolbar">
        <label className="check"><input type="checkbox" checked={hs.enabled} disabled={!hs.slot} onChange={(e) => save({ enabled: e.target.checked })} />
          <span><b>Count my share of House spending in these budgets</b>
            <span className="small muted" style={{ display: 'block' }}>
              {!hs.slot ? 'Your login isn\'t set as one of the two House people yet. Set it under People.'
                : hs.enabled ? (total > 0 ? `This month so far: ${hs.this_month.map((x) => `${money(x.amount)} to ${x.category}`).join(', ')}.`
                  : 'Nothing from House yet this month.')
                : 'Half of each shared House bill (or all of it when it\'s just yours) gets added to the matching Personal budget, like your half of rent going toward Housing.'}
            </span></span>
        </label>
        {hs.enabled && <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Done' : 'Choose categories'}</button>}
      </div>
      {error && <div className="error">{error}</div>}
      {hs.enabled && open && <>
        <div className="list">
          {hs.house_categories.map((c) => (
            <div key={c.id} className="item csv-map">
              <span className="smart-who"><b>House: {c.name}</b></span>
              <select aria-label={`Personal budget for House ${c.name}`} value={hs.map[String(c.id)] ?? ''}
                onChange={(e) => save({ map: { [c.id]: e.target.value || null } })}>
                <option value="">Don't count</option>
                {spend.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          ))}
        </div>
        <label className="field small">So money isn't counted twice, leave out what I send to House from
          <select value={hs.skip_category_id ?? ''} onChange={(e) => save({ skip_category_id: e.target.value || null })}>
            <option value="">Nothing (count both)</option>
            {spend.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <div className="small muted">Your transfers to the House account usually go in that category. With this on, your share of what House actually spent
          replaces them in your budgets. Your transactions themselves don't change.</div>
      </>}
    </section>
  )
}
