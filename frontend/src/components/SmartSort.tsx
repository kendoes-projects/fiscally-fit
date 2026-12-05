import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { money, shortDate } from '../format'
import { CategoryBadge, Icon } from './Icons'

interface Suggestion {
  transaction_id: number; payee: string; description: string; amount: number; posted: string; account: string
  current: string | null; category_id: number; category: string; color: string; confidence: number; reason: string
}
interface Result { suggestions: Suggestion[]; looked_at: number; model: string; history_used: number }
interface Counts { uncategorized: number; unsure: number; ready: boolean; model: string }

/** Runs the bigger hosted model once, on request, over transactions that need a category, using your sorting history.
 *  Nothing changes until you apply the picks. */
export function SmartSortButton({ onOpen }: { onOpen: () => void }) {
  const { book, ai } = useApp()
  const [counts, setCounts] = useState<Counts | null>(null)
  useEffect(() => { api.get<Counts>('/api/ai/deep-sort/count', { book }).then(setCounts).catch(() => setCounts(null)) }, [book])
  if (!ai?.cloud?.ready || !counts) return null
  return (
    <button className="btn smart" onClick={onOpen} disabled={counts.uncategorized + counts.unsure === 0}
      title={`Have ${counts.model} sort your transactions using how you've sorted things before`}>
      <Icon name="ask" size={16} /> Smart sort{counts.uncategorized ? ` (${counts.uncategorized})` : ''}
    </button>
  )
}

export default function SmartSort({ onApplied, onClose }: { onApplied: () => void; onClose: () => void }) {
  const { book, ai } = useApp()
  const [counts, setCounts] = useState<Counts | null>(null)
  const [scope, setScope] = useState<'uncategorized' | 'unsure'>('uncategorized')
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<Result | null>(null)
  const [pick, setPick] = useState<Record<number, { on: boolean; category_id: number }>>({})
  const [error, setError] = useState('')
  const [done, setDone] = useState('')
  const { categories } = useApp()

  const loadCounts = () => { api.get<Counts>('/api/ai/deep-sort/count', { book }).then(setCounts).catch(() => setCounts(null)) }
  useEffect(loadCounts, [book])
  if (!ai?.cloud?.ready || !counts) return null
  const n = scope === 'unsure' ? counts.unsure : counts.uncategorized

  const run = async () => {
    setBusy(true); setError(''); setRes(null); setDone('')
    try {
      const r = await api.post<Result>('/api/ai/deep-sort', { book, scope })
      setRes(r)
      setPick(Object.fromEntries(r.suggestions.map((x) => [x.transaction_id, { on: x.confidence >= 0.7, category_id: x.category_id }])))
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const chosen = Object.entries(pick).filter(([, p]) => p.on)
  const apply = async () => {
    setBusy(true)
    try {
      for (const [id, p] of chosen) await api.patch(`/api/transactions/${id}`, { category_id: p.category_id })
      setDone(`Sorted ${chosen.length} transaction${chosen.length === 1 ? '' : 's'}.`)
      setRes(null); loadCounts(); onApplied()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const cats = categories.filter((c) => c.book === book)

  return (
    <section className="glass card smart-panel">
      <div className="toolbar">
        <h2><Icon name="ask" size={18} style={{ verticalAlign: -3, marginRight: 6, color: 'var(--blue)' }} />Smart sort with {counts.model}</h2>
        <button className="btn plain small" onClick={onClose}>Close</button>
      </div>
      {!res && <>
        <div className="small muted">Runs once, now. {counts.model} studies how you've sorted each place before (your own choices and the
          ones you've confirmed), typical amounts and accounts, then suggests a category for each transaction. You approve every change.
          It sends payee names, amounts, dates and account names to your API provider.</div>
        <div className="seg wrap" role="group" aria-label="What to sort">
          <button type="button" className={scope === 'uncategorized' ? 'on' : ''} onClick={() => setScope('uncategorized')}>Needs a category ({counts.uncategorized})</button>
          <button type="button" className={scope === 'unsure' ? 'on' : ''} onClick={() => setScope('unsure')}>Also re-check quick-sort guesses ({counts.unsure})</button>
        </div>
        <div className="form"><button className="btn" onClick={run} disabled={busy || n === 0}>{busy ? `Sorting ${n}…` : `Sort ${n} now`}</button>
          {busy && <span className="small muted">This can take a minute for a big batch.</span>}</div>
      </>}
      {error && <div className="error">{error}</div>}
      {done && <div className="good small">{done}</div>}
      {res && (
        <>
          <div className="small muted">Looked at {res.looked_at} using {res.history_used} past transactions you've sorted.
            {res.suggestions.length === 0 ? ' No confident changes to suggest.' : ' Picks at 70% or higher are ticked. Change any category before applying.'}</div>
          <div className="list">
            {res.suggestions.map((x) => {
              const p = pick[x.transaction_id]
              const cat = cats.find((c) => c.id === p.category_id)
              return (
                <div key={x.transaction_id} className={`item smart-row${p.on ? ' on' : ''}`}
                  onClick={(e) => { if (!(e.target as HTMLElement).closest('select, input')) setPick({ ...pick, [x.transaction_id]: { ...p, on: !p.on } }) }}>
                  <input type="checkbox" aria-label={`Use this for ${x.payee}`} checked={p.on} onChange={(e) => setPick({ ...pick, [x.transaction_id]: { ...p, on: e.target.checked } })} />
                  <CategoryBadge name={cat?.name} color={cat?.color} size={34} />
                  <span className="smart-who">
                    <b>{x.payee}</b>
                    <span className="small muted">{shortDate(x.posted)} · {x.account}{x.current ? ` · now ${x.current}` : ''}</span>
                    <span className="small smart-why">{x.reason}</span>
                  </span>
                  <select aria-label={`Category for ${x.payee}`} value={p.category_id}
                    onChange={(e) => setPick({ ...pick, [x.transaction_id]: { on: true, category_id: Number(e.target.value) } })}>
                    {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                  <span className={`conf ${x.confidence >= 0.8 ? 'hi' : x.confidence >= 0.6 ? 'mid' : 'lo'}`}>{Math.round(x.confidence * 100)}%</span>
                  <span className={'amt' + (x.amount > 0 ? ' in' : '')}>{x.amount > 0 ? '+' : ''}{money(x.amount)}</span>
                </div>
              )
            })}
          </div>
          <div className="form">
            <button className="btn" onClick={apply} disabled={busy || chosen.length === 0}>{busy ? 'Applying…' : `Apply ${chosen.length}`}</button>
            <button className="btn plain" onClick={() => setPick(Object.fromEntries(Object.entries(pick).map(([k, v]) => [k, { ...v, on: true }])))}>Tick all</button>
            <button className="btn plain" onClick={() => setRes(null)}>Start over</button>
          </div>
        </>
      )}
    </section>
  )
}
