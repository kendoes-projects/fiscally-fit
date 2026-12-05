import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { money0 } from '../format'

interface Ev { date: string; kind: string; title: string; detail: string; amount: number | null; link: string | null; future: boolean }
interface Data { today: string; events: Ev[]; counts: { past: number; future: number } }
const ICON: Record<string, string> = { start: '●', purchase: '🛒', raise: '↑', payoff: '✓', networth: '★', asset: '◆', warranty: '⏱', plan: '▶', setaside: '◎', goal: '⚑', retire: '☀' }
const LABEL: Record<string, string> = { start: 'Tracking', purchase: 'Big purchases', raise: 'Income', payoff: 'Debt', networth: 'Net worth', asset: 'Assets',
  warranty: 'Warranties', plan: 'Budget plan', setaside: 'Set-asides', goal: 'Goals', retire: 'Retirement' }

export default function Timeline() {
  const [d, setD] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [show, setShow] = useState<'all' | 'past' | 'future'>('all')
  const [off, setOff] = useState<Set<string>>(new Set(['start']))
  useEffect(() => { api.get<Data>('/api/timeline').then(setD).catch((e) => setError(e.message)) }, [])
  const years = useMemo(() => {
    if (!d) return []
    const ev = d.events.filter((e) => !off.has(e.kind) && (show === 'all' || (show === 'future') === e.future))
    const by: Record<string, Ev[]> = {}
    for (const e of ev) (by[e.date.slice(0, 4)] ||= []).push(e)
    return Object.entries(by).sort(([a], [b]) => (show === 'past' ? b.localeCompare(a) : a.localeCompare(b)))
  }, [d, show, off])
  if (!d) return <><h1>Timeline</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const kinds = [...new Set(d.events.map((e) => e.kind))]
  const flip = (k: string) => setOff((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n })
  return (
    <>
      <div className="toolbar">
        <h1>Timeline</h1>
        <div className="seg">{([['all', 'All'], ['past', `Behind you (${d.counts.past})`], ['future', `Ahead (${d.counts.future})`]] as const).map(([k, l]) =>
          <button key={k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{l}</button>)}</div>
      </div>
      <div className="form small">{kinds.map((k) => (
        <label key={k} className="sts-check"><input type="checkbox" checked={!off.has(k)} onChange={() => flip(k)} /> {LABEL[k] ?? k}</label>))}</div>
      <section className="glass card timeline">
        {years.length === 0 && <div className="empty">Nothing to show with these filters.</div>}
        {years.map(([y, evs]) => (
          <div key={y} className="tl-year">
            <h2>{y}</h2>
            {evs.map((e, i) => (
              <div key={i} className={`tl-ev${e.future ? ' tl-future' : ''}`}>
                <span className={`tl-dot k-${e.kind}`}>{ICON[e.kind] ?? '•'}</span>
                <span className="tl-date small muted">{new Date(e.date + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: e.kind === 'start' || e.kind === 'purchase' ? 'numeric' : undefined })}</span>
                <span className="tl-body">{e.link ? <Link to={e.link}>{e.title}</Link> : e.title}{e.detail && <span className="small muted"> · {e.detail}</span>}</span>
                {e.amount !== null && <span className="num small">{money0(e.amount)}</span>}
              </div>
            ))}
          </div>
        ))}
      </section>
      <div className="small muted">Ahead = estimates at today's pace: debt payoffs, set-asides due, warranties, plan stages, goals, retirement.</div>
    </>
  )
}
