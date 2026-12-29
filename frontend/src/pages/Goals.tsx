import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Account, api, GoalT } from '../api'
import { money0, parseIso } from '../format'

const STATUS: Record<string, [string, string]> = {
  on_track: ['On track', 'good'], behind: ['Behind', 'up'], done: ['Reached', 'good'],
  no_data: ['Needs a few months of data', 'muted'], no_date: ['No target date', 'muted'],
}

export default function Goals() {
  const [g, setG] = useState<{ monthly_savings: number | null; goals: GoalT[] } | null>(null)
  const [adding, setAdding] = useState(false)
  const load = useCallback(() => {
    api.get<{ monthly_savings: number | null; goals: GoalT[] }>('/api/goals').then(setG)
  }, [])
  useEffect(load, [load])

  const remove = async (id: number) => { if (confirm('Delete this goal?')) { await api.del(`/api/goals/${id}`); load() } }

  return (
    <>
      <div className="toolbar"><h1>Goals</h1><button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => setAdding(!adding)}>{adding ? 'Close' : '+ New goal'}</button></div>
      {adding && <GoalForm onDone={() => { setAdding(false); load() }} />}
      {g && (
        <div className="small muted">
          {g.monthly_savings !== null ? (g.monthly_savings >= 0 ? `Based on your forecast you're putting away about ${money0(g.monthly_savings)} a month.`
            : `Based on your forecast you're spending about ${money0(-g.monthly_savings)} a month more than you bring in, so there's nothing left over for goals yet.`) : 'Once a few months of paychecks are categorized, goals will show whether you are on track.'}
        </div>
      )}
      <div className="item-grid wide">
        {g?.goals.map((x) => (
          <section key={x.id} className="glass card">
            <div className="toolbar"><h2>{x.name}</h2><span className={'small ' + STATUS[x.status][1]}>{STATUS[x.status][0]}</span></div>
            <div style={{ fontSize: 24, fontWeight: 700 }}>{money0(x.current)} <span className="muted small">of {money0(x.target)}</span></div>
            <div className="bar"><div style={{ width: `${x.pct}%`, background: x.status === 'behind' ? 'var(--orange)' : 'var(--green)' }} /></div>
            <div className="small muted">
              {x.target_date ? `By ${parseIso(x.target_date).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })} · save ${money0(x.needed_per_month)}/month` : 'No target date'}
              {x.eta ? ` · at your pace: ${x.eta}` : ''}{x.account ? ` · tracks ${x.account}` : ''}
            </div>
            <div className="form">{!x.account && <SavedInput goal={x} onDone={load} />}<button className="btn danger small" onClick={() => remove(x.id)}>Delete</button></div>
          </section>
        ))}
      </div>
      {g && g.goals.length === 0 && !adding && <div className="glass card empty"><img className="art" src="/art/savings.webp" alt="" width={260} height={195} />No goals yet — an emergency fund, a trip, a down payment.</div>}

      <div className="small muted">Looking for the debt payoff planner? It's now under <Link to="/debt/plan">Debt → Payoff planner</Link>.</div>
    </>
  )
}

function SavedInput({ goal, onDone }: { goal: GoalT; onDone: () => void }) {
  const [v, setV] = useState(String(goal.current))
  return (
    <form className="form" onSubmit={async (e) => { e.preventDefault(); await api.patch(`/api/goals/${goal.id}`, { saved: v }); onDone() }}>
      <input type="number" step="0.01" value={v} onChange={(e) => setV(e.target.value)} aria-label="Saved so far" style={{ width: 120, minHeight: 32 }} />
      <button className="btn plain small">Update saved</button>
    </form>
  )
}

function GoalForm({ onDone }: { onDone: () => void }) {
  const [accounts, setAccounts] = useState<Account[]>([])
  const [f, setF] = useState({ name: '', target: '', target_date: '', account_id: '', saved: '' })
  const [error, setError] = useState('')
  useEffect(() => { api.get<Account[]>('/api/accounts').then((a) => setAccounts(a.filter((x) => x.book === 'personal' && ['savings', 'investment', 'checking'].includes(x.type)))) }, [])
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.post('/api/goals', { name: f.name, target: f.target, target_date: f.target_date ? f.target_date + '-01' : null,
        account_id: f.account_id ? Number(f.account_id) : null, saved: f.saved || '0' })
      onDone()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="glass card form" onSubmit={submit}>
      <label className="field">Goal<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required placeholder="Emergency fund" /></label>
      <label className="field">Amount<input type="number" step="0.01" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} required style={{ width: 120 }} /></label>
      <label className="field">By (optional)<input type="month" value={f.target_date} onChange={(e) => setF({ ...f, target_date: e.target.value })} /></label>
      <label className="field">Track an account<select value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}>
        <option value="">No — I'll enter it</option>{accounts.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}</select></label>
      {!f.account_id && <label className="field">Saved so far<input type="number" step="0.01" value={f.saved} onChange={(e) => setF({ ...f, saved: e.target.value })} style={{ width: 120 }} /></label>}
      <button className="btn">Add goal</button>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
