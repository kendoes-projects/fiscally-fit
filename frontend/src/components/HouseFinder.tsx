import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { money } from '../format'
import { Icon } from './Icons'
import type { MoveResult } from './MoveToHouse'

interface Suggestion {
  id: number; payee: string; description: string; amount: number; posted: string; account: string; category: string | null
  house_category_id: number | null; house_category: string | null; split: string; confidence: number; reason: string
}
interface Found { model: string | null; used_ai: boolean; looked_at: number; suggestions: Suggestion[] }
interface Options { accounts: { id: number; name: string }[]; default_account: string; categories: { id: number; name: string; kind: string }[] }
type Pick = { on: boolean; category_id: number | null; split: string }

const day = (s: string) => new Date(s + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

/** Flags Personal transactions that look like House costs and recommends a move. Runs only when you press the button. */
export default function HouseFinder({ start, end, onClose, onDone }: { start?: string; end?: string; onClose: () => void; onDone: (msg: string, r?: MoveResult) => void }) {
  const { ai, people } = useApp()
  const cloudReady = !!ai?.cloud?.ready
  const [useAI, setUseAI] = useState(cloudReady)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [found, setFound] = useState<Found | null>(null)
  const [pick, setPick] = useState<Record<number, Pick>>({})
  const [opts, setOpts] = useState<Options | null>(null)
  const [account, setAccount] = useState('')

  useEffect(() => {
    api.get<Options>('/api/move-to-house').then((o) => {
      setOpts(o)
      const existing = o.accounts.find((a) => a.name === o.default_account)
      setAccount(existing ? `acct:${existing.id}` : `new:${o.default_account}`)
    }).catch(() => undefined)
  }, [])

  const run = async () => {
    setBusy(useAI ? `Looking, then checking with ${ai?.cloud?.model || 'the bigger model'}…` : 'Looking…'); setError(''); setFound(null)
    try {
      const r = await api.post<Found>('/api/move-to-house/find', { start, end, use_ai: useAI })
      setFound(r)
      setPick(Object.fromEntries(r.suggestions.map((x) => [x.id, { on: x.confidence >= 0.7, category_id: x.house_category_id, split: x.split }])))
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  const chosen = Object.entries(pick).filter(([, p]) => p.on)
  const move = async () => {
    setBusy('Moving…'); setError('')
    try {
      const r = await api.post<MoveResult>('/api/move-to-house', {
        ids: chosen.map(([id]) => Number(id)), account,
        rows: chosen.map(([id, p]) => ({ id: Number(id), category_id: p.category_id, split: p.split })),
      })
      onDone(`Moved ${r.moved} to House (${r.account}).${r.uncategorized ? ` ${r.uncategorized} need a House category.` : ''} Each has a “Move back” button on the House side.`, r)
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  const set = (id: number, p: Partial<Pick>) => setPick((all) => ({ ...all, [id]: { ...all[id], ...p } }))

  return (
    <section className="glass card smart-panel">
      <div className="toolbar">
        <h2><Icon name="house" size={18} style={{ verticalAlign: -3, marginRight: 6, color: 'var(--blue)' }} />Find House costs in Personal</h2>
        <button className="btn plain small" onClick={onClose}>Close</button>
      </div>
      {!found && <>
        <div className="small muted">Looks through your Personal spending{start || end ? ' in the dates you picked' : ''} for places the House side
          normally pays (utilities, internet, rent, pet supplies…), places you've paid from House before, and months when House had no spending.
          Nothing moves until you approve it.</div>
        {cloudReady && <label className="check small"><input type="checkbox" checked={useAI} onChange={(e) => setUseAI(e.target.checked)} />
          Have {ai?.cloud?.model} double-check each one and suggest the House category and split (sends payee names, amounts and dates to your API provider)</label>}
        <div className="form"><button className="btn" onClick={run} disabled={!!busy}>{busy || 'Find House costs'}</button></div>
      </>}
      {error && <div className="error">{error}</div>}
      {found && <>
        <div className="small muted">Looked at {found.looked_at.toLocaleString()} Personal transactions{found.used_ai ? ` and checked the likely ones with ${found.model}` : ''}.
          {found.suggestions.length === 0 ? ' Nothing looks like a House cost.' : ' Ones at 70% or higher are ticked; change the House category or split before moving.'}</div>
        <div className="list">
          {found.suggestions.map((x) => {
            const p = pick[x.id]
            return (
              <div key={x.id} className={`item smart-row${p.on ? ' on' : ''}`}
                onClick={(e) => { if (!(e.target as HTMLElement).closest('select, input')) set(x.id, { on: !p.on }) }}>
                <input type="checkbox" aria-label={`Move ${x.payee}`} checked={p.on} onChange={(e) => set(x.id, { on: e.target.checked })} />
                <span className="smart-who">
                  <b>{x.payee}</b>
                  <span className="small muted">{day(x.posted)} · {x.account}{x.category ? ` · now ${x.category}` : ''}</span>
                  <span className="small smart-why">{x.reason}</span>
                </span>
                <select aria-label={`House category for ${x.payee}`} value={p.category_id ?? ''}
                  onChange={(e) => set(x.id, { on: true, category_id: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">Sort automatically</option>
                  {opts?.categories.filter((c) => c.kind === 'expense').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <select aria-label={`Split for ${x.payee}`} value={p.split} onChange={(e) => set(x.id, { split: e.target.value })} style={{ maxWidth: 130 }}>
                  <option value="shared">50/50</option>
                  <option value="a">{people.a} only</option>
                  <option value="b">{people.b} only</option>
                </select>
                <span className={`conf ${x.confidence >= 0.8 ? 'hi' : x.confidence >= 0.6 ? 'mid' : 'lo'}`}>{Math.round(x.confidence * 100)}%</span>
                <span className="amt">{money(x.amount)}</span>
              </div>
            )
          })}
        </div>
        {found.suggestions.length > 0 && (
          <div className="form">
            {opts && <label className="small move-acct">Into
              <select value={account} onChange={(e) => setAccount(e.target.value)}>
                {!opts.accounts.some((a) => a.name === opts.default_account) && <option value={`new:${opts.default_account}`}>New: {opts.default_account}</option>}
                {opts.accounts.map((a) => <option key={a.id} value={`acct:${a.id}`}>{a.name}</option>)}
              </select></label>}
            <button className="btn" onClick={move} disabled={!!busy || chosen.length === 0}>{busy || `Move ${chosen.length} to House`}</button>
            <button className="btn plain" onClick={() => setPick(Object.fromEntries(Object.entries(pick).map(([k, v]) => [k, { ...v, on: true }])))}>Tick all</button>
            <button className="btn plain" onClick={() => setFound(null)}>Start over</button>
          </div>
        )}
      </>}
    </section>
  )
}
