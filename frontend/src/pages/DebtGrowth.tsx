import { Fragment, useEffect, useState } from 'react'
import { api } from '../api'
import { StackBars } from '../components/Charts'
import DebtTabs from '../components/DebtTabs'
import { money, money0 } from '../format'

interface Row { start: number | null; end: number | null; payments: number; interest: number; fees: number; new_charges: number; principal_paid: number; estimated: boolean }
interface Totals { payments: number; interest: number; fees: number; new_charges: number; principal_paid: number; interest_share: number | null }
interface Outlook { months: number | null; interest: number | null; payment: number; date: string | null; note?: string }
interface Debt { id: number; name: string; type: string; kind: string; apr: number | null; balance: number; months: (Row | null)[]; totals: Totals; outlook: Outlook | null; tracked: boolean }
interface Month { month: string; label: string; payments: number; interest: number; fees: number; new_charges: number; principal_paid: number; balance: number | null }
interface Data { months: Month[]; debts: Debt[]; totals: Totals & { balance: number; future_interest: number } }

const mlabel = (m: string) => { const [y, mo] = m.split('-').map(Number); return new Date(y, mo - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' }) }

export default function DebtGrowth() {
  const [months, setMonths] = useState(12)
  const [d, setD] = useState<Data | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { setD(null); api.get<Data>('/api/debt/growth', { months }).then(setD).catch((e) => setError(e.message)) }, [months])
  return (
    <>
      <DebtTabs />
      <div className="toolbar">
        <h1>Principal vs interest</h1>
        <div className="seg">{[6, 12, 24].map((n) => <button key={n} className={months === n ? 'on' : ''} onClick={() => setMonths(n)}>{n} mo</button>)}</div>
      </div>
      <p className="muted small" style={{ marginTop: -6 }}>Each month: how much of what you paid actually shrank your debt (principal) and how much went to interest and fees — and how much new borrowing was added.</p>
      {error && <div className="error">{error}</div>}
      {!d && !error && <div className="muted">Adding it up…</div>}
      {d && (
        <>
          <div className="tiles">
            <div className="glass tile"><span className="label">Paid on debt</span><span className="value">{money0(d.totals.payments)}</span><span className="sub">last {months} months</span></div>
            <div className="glass tile"><span className="label">Went to principal</span><span className="value pos">{money0(d.totals.principal_paid)}</span><span className="sub">actually paid down</span></div>
            <div className="glass tile"><span className="label">Went to interest &amp; fees</span><span className="value neg">{money0(d.totals.interest + d.totals.fees)}</span>
              <span className="sub">{d.totals.interest_share !== null ? `${d.totals.interest_share.toFixed(0)}% of payments` : '—'}</span></div>
            <div className="glass tile"><span className="label">Interest still ahead</span><span className="value">{money0(d.totals.future_interest)}</span><span className="sub">at today's payments, on debts with an APR</span></div>
          </div>
          <section className="glass card">
            <h2>All debts, month by month</h2>
            <StackBars data={d.months.map((m) => ({ ...m, label: m.label, interest_fees: Math.round((m.interest + m.fees) * 100) / 100 }))}
              bars={[{ key: 'principal_paid', name: 'Principal paid', color: '#2fbf71' }, { key: 'interest_fees', name: 'Interest & fees', color: '#e5484d' },
                { key: 'new_charges', name: 'New borrowing', color: 'rgba(120,120,255,0.55)', stack: 'new' }]}
              line={{ key: 'balance', name: 'Total balance', color: '#f5be28' }} />
            <div className="small muted">Green + red = what you paid. Purple = new card purchases (debt added). The yellow line is the total balance where it's known.</div>
          </section>
          <section className="glass card">
            <h2>By debt</h2>
            <div className="table-scroll"><table className="table statement-table">
              <thead><tr><th>Debt</th><th className="num">APR</th><th className="num">Balance</th><th className="num">Paid</th><th className="num">Principal</th>
                <th className="num">Interest &amp; fees</th><th className="num">Payoff at this pace</th></tr></thead>
              <tbody>
                {d.debts.map((x) => (
                  <Fragment key={x.id}>
                    <tr onClick={() => setOpen(open === x.id ? null : x.id)} style={{ cursor: 'pointer' }}>
                      <td>{open === x.id ? '▾' : '▸'} {x.name}<div className="small muted">{x.type === 'credit' ? 'card' : x.kind === 'auto' ? 'auto loan' : x.kind === 'student' ? 'student loan' : 'loan'}{x.tracked ? ' · from the loan tab' : ''}</div></td>
                      <td className="num">{x.apr !== null ? `${x.apr.toFixed(2)}%` : '—'}</td>
                      <td className="num">{money0(x.balance)}</td>
                      <td className="num">{money0(x.totals.payments)}</td>
                      <td className="num pos">{money0(x.totals.principal_paid)}</td>
                      <td className="num neg">{money0(x.totals.interest + x.totals.fees)}{x.totals.interest_share !== null ? <span className="small muted"> · {x.totals.interest_share.toFixed(0)}%</span> : null}</td>
                      <td className="num small">{x.outlook?.months ? <>{x.outlook.months} mo · {money0(x.outlook.interest ?? 0)} interest<div className="muted">paying {money0(x.outlook.payment)}/mo{x.outlook.date ? `, done ${mlabel(x.outlook.date)}` : ''}</div></>
                        : x.balance < 0.01 ? 'paid off' : <span className="muted">{x.outlook?.note ?? '—'}</span>}</td>
                    </tr>
                    {open === x.id && (
                      <tr key={`${x.id}-m`}><td colSpan={7} style={{ padding: 0 }}>
                        <table className="table statement-table small" style={{ margin: '4px 0 8px' }}>
                          <thead><tr><th>Month</th><th className="num">Start</th><th className="num">Paid</th><th className="num">Interest</th><th className="num">Fees</th><th className="num">New charges</th><th className="num">Principal paid</th><th className="num">End</th></tr></thead>
                          <tbody>{x.months.map((r, i) => r && (
                            <tr key={i}><td>{mlabel(d.months[i].month)}{r.estimated ? <span className="muted" title="No balances that month: estimated from the APR"> *</span> : null}</td>
                              <td className="num muted">{r.start !== null ? money0(r.start) : '—'}</td><td className="num">{money(r.payments)}</td>
                              <td className="num neg">{money(r.interest)}</td><td className="num">{r.fees ? money(r.fees) : '—'}</td>
                              <td className="num">{r.new_charges ? money(r.new_charges) : '—'}</td><td className="num pos">{money(r.principal_paid)}</td>
                              <td className="num muted">{r.end !== null ? money0(r.end) : '—'}</td></tr>))}</tbody>
                        </table>
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table></div>
            <div className="small muted">
              Student and auto loans come from their tabs (interest first, the way servicers apply payments). Cards use the
              interest and fee lines on the card. Other loans work it out from the balance; * = estimated from the APR.
              Add an APR on an account to get its payoff outlook.
            </div>
          </section>
        </>
      )}
    </>
  )
}
