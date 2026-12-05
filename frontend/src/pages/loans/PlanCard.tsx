import { FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import { Trend } from '../../components/Charts'
import { money, money0, shortDate } from '../../format'
import { Lump, PlanSettings, Overview, PlanResult, useKind, monthName, span, STRATEGY } from './shared'

export function PlanCard({ ov, auto }: { ov: Overview; auto?: boolean }) {
  const K = useKind()
  const [plan, setPlan] = useState<PlanSettings>(ov.plan)
  const [res, setRes] = useState<PlanResult | null>(null)
  const [saving, setSaving] = useState(false)
  const [showAll, setShowAll] = useState(false)
  const first = useRef(true)

  useEffect(() => { api.get<PlanResult>(`${K.base}/plan`).then(setRes) }, [ov])
  useEffect(() => {
    if (first.current) { first.current = false; return }
    setSaving(true)
    const t = setTimeout(() => api.post<PlanResult>(`${K.base}/plan`, plan).then((r) => { setRes(r); setSaving(false) }), 350)
    return () => clearTimeout(t)
  }, [plan])

  const upd = (p: Partial<PlanSettings>) => setPlan({ ...plan, ...p })
  const order = plan.order.length ? plan.order : (res?.loans.map((l) => l.id) ?? [])
  const move = (id: number, d: number) => {
    const o = [...order]
    const i = o.indexOf(id)
    if (i < 0 || i + d < 0 || i + d >= o.length) return
    ;[o[i], o[i + d]] = [o[i + d], o[i]]
    upd({ order: o, strategy: 'custom' })
  }
  const names = Object.fromEntries(ov.loans.map((l) => [l.id, l]))
  const b = res?.baseline, r = res?.result
  const rows = res?.rows ?? []
  const shown = showAll ? rows : rows.slice(0, 12)

  return (
    <section className="glass card">
      <div className="toolbar"><h2>Payoff plan</h2><span className="small muted">{saving ? 'Saving…' : 'Saved · change anything any time'}</span></div>

      <div className="plan-controls">
        {ov.loans.length > 1 && <div className="field">Where extra money goes
          <div className="seg wrap">
            {STRATEGY.map(([k, label]) => (
              <button key={k} type="button" className={plan.strategy === k ? 'on' : ''} onClick={() => upd({ strategy: k, order: k === 'custom' ? order : plan.order })}>{label}</button>
            ))}
          </div>
          <span className="small muted">{STRATEGY.find(([k]) => k === plan.strategy)?.[2]}</span>
        </div>}

        <label className="field">Extra each month, on top of {money(res?.required ?? ov.totals.payment)}
          <div className="form" style={{ gap: 6 }}>
            <input type="number" min={0} step={25} value={plan.extra || ''} placeholder="0"
              onChange={(e) => upd({ extra: Math.max(0, Number(e.target.value) || 0) })} style={{ width: 110 }} />
            {[0, 50, 100, 250].map((v) => (
              <button key={v} type="button" className={`btn small ${plan.extra === v ? '' : 'plain'}`} onClick={() => upd({ extra: v })}>{v ? `+$${v}` : 'None'}</button>
            ))}
          </div>
        </label>

        <label className="field">Or: debt-free by
          <div className="form" style={{ gap: 6 }}>
            <input type="month" value={plan.target ?? ''} min={ov.today.slice(0, 7)} onChange={(e) => upd({ target: e.target.value || null })} />
            {plan.target && res?.needed_extra !== undefined && (
              res.needed_extra === null ? <span className="small up">Too soon to reach</span>
                : res.needed_extra === plan.extra ? <span className="small good">✓ on track</span>
                  : <button type="button" className="btn small" onClick={() => upd({ extra: res.needed_extra as number })}>
                      Use +{money0(res.needed_extra)}/mo
                    </button>
            )}
          </div>
          {plan.target && res?.needed_extra !== null && res?.needed_extra !== undefined &&
            <span className="small muted">Needs {money0(res.needed_extra)} extra a month ({money0((res.required ?? 0) + res.needed_extra)} total).</span>}
        </label>
      </div>

      {plan.strategy === 'custom' && (
        <div className="sub-card">
          <b>Order for extra money</b>
          {order.map((id, i) => names[id] && (
            <div key={id} className="line" style={{ alignItems: 'center' }}>
              <span>{i + 1}. <b>{names[id].name}</b> <span className="muted small">{names[id].rate.toFixed(2)}% · {money0(names[id].balance)}</span></span>
              <span className="form" style={{ gap: 4 }}>
                <button type="button" className="btn plain small" onClick={() => move(id, -1)} disabled={i === 0} aria-label={`Move ${names[id].name} up`}>↑</button>
                <button type="button" className="btn plain small" onClick={() => move(id, 1)} disabled={i === order.length - 1} aria-label={`Move ${names[id].name} down`}>↓</button>
              </span>
            </div>
          ))}
        </div>
      )}

      <details className="sub-card">
        <summary><b>More options</b> <span className="small muted">
          {[plan.lumps.length ? `${plan.lumps.length} one-time payment${plan.lumps.length > 1 ? 's' : ''}` : '',
            plan.discount.enabled ? 'auto-debit discount' : '', !plan.rollover ? 'no roll-over' : ''].filter(Boolean).join(' · ')}</span></summary>
        <Lumps lumps={plan.lumps} onChange={(lumps) => upd({ lumps })} />
        <label className="check"><input type="checkbox" checked={plan.rollover} onChange={(e) => upd({ rollover: e.target.checked })} />
          When a loan is paid off, keep paying its monthly amount toward the next one</label>
        {!auto && <>
        <label className="check"><input type="checkbox" checked={plan.discount.enabled}
          onChange={(e) => upd({ discount: { ...plan.discount, enabled: e.target.checked } })} />
          Count the auto-debit rate discount</label>
        {plan.discount.enabled && (
          <div className="form">
            <label className="field">Rate cut %<input type="number" step="0.05" min={0} value={plan.discount.pct}
              onChange={(e) => upd({ discount: { ...plan.discount, pct: Number(e.target.value) } })} style={{ width: 80 }} /></label>
            <label className="field">Until<input type="date" value={plan.discount.until}
              onChange={(e) => upd({ discount: { ...plan.discount, until: e.target.value } })} /></label>
            <label className="field">Then %<input type="number" step="0.05" min={0} value={plan.discount.after_pct}
              onChange={(e) => upd({ discount: { ...plan.discount, after_pct: Number(e.target.value) } })} style={{ width: 80 }} /></label>
          </div>
        )}
        <div className="small muted">Many servicers lower your rate a little (often 0.25%) when you sign up for automatic payments.
          Only turn this on if the rates you imported don't already include it.</div>
        </>}
      </details>

      {b && r && (
        <>
          <div className="split2">
            <div className="sub-card">
              <b>Regular payments</b>
              <div className="line"><span className="muted">Debt-free</span><span>{monthName(b.payoff)}</span></div>
              <div className="line"><span className="muted">Time left</span><span>{span(b.months)}</span></div>
              <div className="line"><span className="muted">Interest still to pay</span><span>{money(b.total_interest)}</span></div>
              <div className="line"><span className="muted">Total you'll pay</span><span>{money(b.total_paid)}</span></div>
            </div>
            <div className="sub-card" style={{ outline: res.saved_interest > 0.5 ? '2px solid var(--green)' : undefined }}>
              <b>Your plan</b>
              <div className="line"><span className="muted">Debt-free</span><span>{monthName(r.payoff)}</span></div>
              <div className="line"><span className="muted">Time left</span><span>{span(r.months)}</span></div>
              <div className="line"><span className="muted">Interest still to pay</span><span>{money(r.total_interest)}</span></div>
              <div className="line"><span className="muted">Total you'll pay</span><span>{money(r.total_paid)}</span></div>
            </div>
            <div className="sub-card">
              <b>Difference</b>
              <div className="line"><span className="muted">Interest saved</span><span className={res.saved_interest > 0.5 ? 'good' : ''}>{money(res.saved_interest)}</span></div>
              <div className="line"><span className="muted">Done sooner by</span><span className={res.months_sooner ? 'good' : ''}>{res.months_sooner ? span(res.months_sooner) : '—'}</span></div>
              <div className="line"><span className="muted">Monthly payment</span><span>{money((res.required) + plan.extra)}</span></div>
            </div>
          </div>

          <Trend data={res.series} lines={[{ key: 'standard', name: 'Regular payments', color: '#8e8e93' }, { key: 'plan', name: 'Your plan', color: 'var(--chart-in)' }]} height={220} />

          <div className="scroll"><table>
            <thead><tr><th>Payoff order</th><th className="num">Rate</th><th className="num">Owed now</th><th>Paid off (plan)</th><th>Paid off (regular)</th></tr></thead>
            <tbody>{res.loans.map((l, i) => (
              <tr key={l.id}><td>{i + 1}. <b>{l.name}</b></td><td className="num">{l.rate.toFixed(2)}%</td><td className="num">{money(l.balance)}</td>
                <td className={l.plan && l.standard && l.plan < l.standard ? 'good' : ''}>{monthName(l.plan)}</td><td className="muted">{monthName(l.standard)}</td></tr>
            ))}</tbody>
          </table></div>

          <div>
            <div className="toolbar"><b>Payment schedule</b><span className="small muted">{rows.length} payments</span></div>
            <div className="scroll"><table>
              <thead><tr><th>Date</th><th className="num">Payment</th><th className="num">To interest</th><th className="num">To principal</th><th className="num">Left to pay</th><th /></tr></thead>
              <tbody>{shown.map((x) => (
                <tr key={x.date}>
                  <td>{new Date(x.date + 'T00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}</td>
                  <td className="num">{money(x.payment)}</td><td className="num">{money(x.interest)}</td><td className="num">{money(x.principal)}</td>
                  <td className="num">{money(x.balance)}</td>
                  <td className="small">{x.lump > 0 && <span className="tag">+{money0(x.lump)} one-time</span>} {x.paid_off.length > 0 && <span className="good">✓ {x.paid_off.join(', ')} paid off</span>}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {rows.length > 12 && <button className="btn plain small" onClick={() => setShowAll(!showAll)}>{showAll ? 'Show less' : `Show all ${rows.length}`}</button>}
          </div>
        </>
      )}
    </section>
  )
}

export function Lumps({ lumps, onChange }: { lumps: Lump[]; onChange: (l: Lump[]) => void }) {
  const [f, setF] = useState({ date: '', amount: '', note: '' })
  const add = (e: FormEvent) => {
    e.preventDefault()
    if (!f.date || !(Number(f.amount) > 0)) return
    onChange([...lumps, { date: f.date, amount: Number(f.amount), note: f.note }].sort((a, b) => a.date.localeCompare(b.date)))
    setF({ date: '', amount: '', note: '' })
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <b className="small">One-time extra payments</b>
      {lumps.map((l, i) => (
        <div key={i} className="line"><span>{shortDate(l.date)} · <b>{money(l.amount)}</b> <span className="muted small">{l.note}</span></span>
          <button type="button" className="btn danger small" onClick={() => onChange(lumps.filter((_, j) => j !== i))}>Remove</button></div>
      ))}
      <form className="form" onSubmit={add}>
        <label className="field">Date<input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} required /></label>
        <label className="field">Amount<input type="number" step="0.01" min={1} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required style={{ width: 110 }} /></label>
        <label className="field">Note<input value={f.note} placeholder="Tax refund" onChange={(e) => setF({ ...f, note: e.target.value })} style={{ width: 140 }} /></label>
        <button className="btn plain">Add</button>
      </form>
    </div>
  )
}

// ------------------------------------------------------------------ payments
