import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { money, money0 } from '../format'

interface Commit { date: string; name: string; amount: number; kind: string; estimate?: boolean }
export interface Sts {
  ready: boolean; reason?: string | null; safe: number; per_day: number; days: number; label: string; horizon: string
  end: string; payday: string | null; account: { id: number; name: string; balance: number }; as_of: string | null
  stale: boolean; start: number; lowest: { date: string; balance: number }; line: number; hold: number
  held: { name: string; amount: number }[]; usual_daily: number; bills: number; commitments: Commit[]
  warnings: string[]; confidence: 'good' | 'medium' | 'low'; prefs: { horizon: string; hold_set_asides: boolean }
}
const day = (s: string) => new Date(s + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

/** Safe to spend: extra money you can spend before payday and still stay above your low-balance line. */
export default function SafeToSpend({ compact, accountId }: { compact?: boolean; accountId?: number | null }) {
  const [d, setD] = useState<Sts | null>(null)
  const [horizon, setHorizon] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    api.get<Sts>('/api/safe-to-spend', { account_id: accountId ?? undefined, horizon: horizon ?? undefined })
      .then((r) => { setD(r); setError('') }).catch((e) => setError(e.message))
  }, [accountId, horizon])
  const setPref = async (p: Partial<Sts['prefs']>) => {
    await api.put('/api/safe-to-spend/prefs', p).catch(() => {})
    if (p.horizon) setHorizon(p.horizon); else setHorizon((h) => h === null ? '' : null)
  }

  if (error) return compact ? null : <div className="error">{error}</div>
  if (!d) return compact ? null : <section className="glass card muted">Working out what's safe to spend…</section>
  if (!d.ready) return compact ? null : <section className="glass card muted">{d.reason}</section>

  const head = (
    <div className="sts-head">
      <div>
        <div className="small muted">Safe to spend {d.label}</div>
        <div className={`sts-big ${d.safe > 0 ? 'pos' : 'neg'}`}>{money0(d.safe)}</div>
        <div className="small muted">
          {d.safe > 0 ? <>about {money0(d.per_day)}/day for {d.days} day{d.days === 1 ? '' : 's'}, on top of your usual {money0(d.usual_daily)}/day</>
            : d.reason}
        </div>
      </div>
      <div className="sts-side small">
        <span className={`tag c-${d.confidence}`}>{d.confidence === 'good' ? 'Up to date' : d.confidence === 'medium' ? 'Some estimates' : 'Check the data'}</span>
        <span className="muted">{d.account.name} · {d.as_of ? `as of ${day(d.as_of)}` : 'balance date unknown'}</span>
      </div>
    </div>
  )
  if (compact) {
    return (
      <Link to="/calendar" className="glass card sts sts-compact" style={{ textDecoration: 'none', color: 'inherit' }}>
        {head}
      </Link>
    )
  }
  return (
    <section className="glass card sts">
      {head}
      <div className="sts-math small">
        <span>{money(d.start)} now</span>
        <span>− {money(d.bills)} bills &amp; card payments</span>
        <span>− usual spending</span>
        <span>→ lowest {money(d.lowest.balance)} on {day(d.lowest.date)}</span>
        <span>− {money0(d.line)} low-balance line</span>
        {d.hold > 0 && <span>− {money0(d.hold)} set-asides</span>}
        <span>= <strong>{money0(d.safe)}</strong></span>
      </div>
      {d.warnings.map((w) => <div key={w} className="small warn-text">{w}</div>)}
      <div className="sts-controls">
        <div className="seg" role="group" aria-label="How far ahead">
          {[['payday', 'Until payday'], ['7', '7 days'], ['14', '14 days'], ['30', '30 days']].map(([k, l]) => (
            <button key={k} className={d.horizon === k ? 'on' : ''} onClick={() => setPref({ horizon: k })}>{l}</button>
          ))}
        </div>
        <label className="small sts-check"><input type="checkbox" checked={d.prefs.hold_set_asides}
          onChange={(e) => setPref({ hold_set_asides: e.target.checked })} /> Hold back set-asides{d.hold ? ` (${money0(d.hold)})` : ''}</label>
        <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Hide' : `What's coming out (${d.commitments.length})`}</button>
      </div>
      {open && (
        <div className="list small">
          {d.commitments.map((c, i) => (
            <div key={i} className="item" style={{ display: 'flex', gap: 10 }}>
              <span className="muted" style={{ minWidth: 56 }}>{day(c.date)}</span>
              <span style={{ flex: 1 }}>{c.name}{c.estimate ? <span className="muted"> · estimate</span> : null}</span>
              <span className="num">{money(c.amount)}</span>
            </div>
          ))}
          {d.held.map((h) => (
            <div key={h.name} className="item" style={{ display: 'flex', gap: 10 }}>
              <span className="muted" style={{ minWidth: 56 }}>this mo.</span><span style={{ flex: 1 }}>Set-aside: {h.name}</span>
              <span className="num">{money(-h.amount)}</span>
            </div>
          ))}
        </div>
      )}
      <div className="small muted">A guide, not your bank's available balance: bank data comes in a few times a day at most, and anything you put on a card now is paid later.</div>
    </section>
  )
}
