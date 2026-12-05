import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Trend } from '../components/Charts'
import DebtTabs from '../components/DebtTabs'
import { money, money0, shortDate } from '../format'

interface Row {
  id: number; name: string; institution: string; group: string; balance: number; apr: number | null
  monthly_interest: number | null; payment: number | null; payment_guessed: boolean; limit: number | null
  utilization: number | null; as_of: string | null; source: 'tracked' | 'bank' | 'manual'; link: string | null
}
interface Group {
  key: string; label: string; balance: number; share: number; count: number; payment: number
  monthly_interest: number; apr: number | null; limit: number | null; link: string | null
}
interface DebtTotal {
  today: string; total: number; count: number; payment: number; monthly_interest: number; daily_interest: number
  apr: number | null; missing_rates: string[]; groups: Group[]; accounts: Row[]
  history: { month: string; date: string; total: number }[]; change: { since: string; amount: number } | null
  debt_free: string | null; payoff_interest: number | null
}

const COLORS: Record<string, string> = { credit: '#FF4267', student: '#3629B7', auto: '#0091FF', other: '#FFAF2A' }
const SOURCE = { tracked: 'interest worked out daily', bank: 'from your bank', manual: 'entered by hand' }

/** Every credit card and loan, added up. */
export default function Debt() {
  const [d, setD] = useState<DebtTotal | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.get<DebtTotal>('/api/debt').then(setD).catch((e) => setError((e as Error).message)) }, [])

  if (error) return <><DebtTabs /><h1>Total debt</h1><div className="error">{error}</div></>
  if (!d) return <><DebtTabs /><h1>Total debt</h1><div className="muted">Loading…</div></>
  if (d.count === 0) return (
    <>
      <DebtTabs />
      <h1>Total debt</h1>
      <section className="glass card empty">No debt to show. Credit cards and loans appear here once they're on <Link to="/accounts">Accounts</Link> as
        Credit card or Loan, or set up on <Link to="/debt/student">Student loans</Link> or <Link to="/debt/auto">Auto loan</Link>.</section>
    </>
  )

  const cards = d.groups.find((g) => g.key === 'credit')
  return (
    <>
      <DebtTabs />
      <div className="toolbar"><h1>Total debt</h1><span className="small muted">as of today, {shortDate(d.today)}</span></div>

      <div className="tiles">
        <div className="glass tile hero coral">
          <span className="label">You owe in total</span>
          <span className="value">{money(d.total)}</span>
          <span className="sub">across {d.count} {d.count === 1 ? 'card or loan' : 'cards and loans'}
            {d.change ? ` · ${d.change.amount <= 0 ? 'down' : 'up'} ${money0(Math.abs(d.change.amount))} since ${d.change.since}` : ''}</span>
        </div>
        <div className="glass tile">
          <span className="label">Monthly payments</span>
          <span className="value">{money(d.payment)}</span>
          <span className="sub">regular payments and card minimums</span>
        </div>
        <div className="glass tile">
          <span className="label">Interest costing you</span>
          <span className="value">{money(d.monthly_interest)}<span className="small muted"> / mo</span></span>
          <span className="sub">≈ {money(d.daily_interest)} a day{d.missing_rates.length ? ' · not counting cards with no rate set' : ''}</span>
        </div>
        <div className="glass tile">
          <span className="label">Debt-free</span>
          <span className="value">{d.debt_free ?? '—'}</span>
          <span className="sub">{d.debt_free ? `paying what you pay now · ${money0(d.payoff_interest ?? 0)} more interest` : 'not at current payments'}
            {d.apr !== null ? ` · ${d.apr.toFixed(2)}% average rate` : ''}</span>
        </div>
      </div>

      <section className="glass card">
        <div className="toolbar"><h2>What it's made of</h2></div>
        <div className="debt-bar" role="img" aria-label={d.groups.map((g) => `${g.label} ${g.share}%`).join(', ')}>
          {d.groups.map((g) => <i key={g.key} style={{ width: `${g.share}%`, background: COLORS[g.key] }} title={`${g.label}: ${money(g.balance)}`} />)}
        </div>
        <div className="debt-groups">
          {d.groups.map((g) => (
            <div key={g.key} className="debt-group">
              <div className="debt-head"><span className="dot" style={{ background: COLORS[g.key] }} /><b>{g.label}</b>
                <span className="muted small">{g.share}%</span></div>
              <div className="debt-amt">{money(g.balance)}</div>
              <div className="small muted">
                {money(g.payment)}/mo{g.monthly_interest ? ` · ${money(g.monthly_interest)} interest/mo` : ''}{g.apr !== null ? ` · ${g.apr.toFixed(2)}%` : ''}
                {g.limit ? ` · ${Math.round((g.balance / g.limit) * 100)}% of ${money0(g.limit)} limit` : ''}
              </div>
              {g.link && <Link className="small" to={g.link}>Open {g.label.toLowerCase()} →</Link>}
            </div>
          ))}
        </div>
      </section>

      {d.history.length >= 2 && (
        <section className="glass card">
          <div className="toolbar"><h2>Over time</h2><span className="small muted">month-end totals</span></div>
          <Trend data={d.history} xKey="month" lines={[{ key: 'total', name: 'Total debt', color: 'var(--coral)' }]} height={220} />
        </section>
      )}

      <section className="glass card">
        <div className="toolbar"><h2>Every card and loan</h2></div>
        <div className="table-scroll">
          <table className="debt-table">
            <thead><tr><th>Debt</th><th className="num">Owed</th><th className="num">Rate</th><th className="num">Payment</th>
              <th className="num">Interest / mo</th><th className="num">Share</th></tr></thead>
            <tbody>
              {d.groups.map((g) => [
                <tr key={g.key} className="debt-sub"><td colSpan={6}><span className="dot" style={{ background: COLORS[g.key] }} />{g.label}</td></tr>,
                ...d.accounts.filter((r) => r.group === g.key && r.balance >= 0.01).map((r) => (
                  <tr key={r.id}>
                    <td><b>{r.link ? <Link to={r.link}>{r.name}</Link> : r.name}</b>
                      <div className="small muted">{[r.institution, SOURCE[r.source], r.as_of ? `balance ${shortDate(r.as_of)}` : ''].filter(Boolean).join(' · ')}
                        {r.utilization !== null ? ` · ${r.utilization}% of ${money0(r.limit!)} limit` : ''}</div></td>
                    <td className="num"><b>{money(r.balance)}</b></td>
                    <td className="num">{r.apr !== null ? `${r.apr.toFixed(2)}%` : <Link to="/accounts" className="small">add rate</Link>}</td>
                    <td className="num">{r.payment !== null ? money(r.payment) : '—'}{r.payment_guessed && <div className="small muted">est. minimum</div>}</td>
                    <td className="num">{r.monthly_interest !== null ? money(r.monthly_interest) : '—'}</td>
                    <td className="num">{d.total ? `${Math.round((r.balance / d.total) * 100)}%` : ''}</td>
                  </tr>
                )),
              ])}
              <tr className="debt-total"><td>Total</td><td className="num">{money(d.total)}</td><td className="num">{d.apr !== null ? `${d.apr.toFixed(2)}%` : ''}</td>
                <td className="num">{money(d.payment)}</td><td className="num">{money(d.monthly_interest)}</td><td className="num">100%</td></tr>
            </tbody>
          </table>
        </div>
        {d.accounts.some((r) => r.balance < 0.01) && (
          <div className="small muted">Paid off or at $0 right now: {d.accounts.filter((r) => r.balance < 0.01).map((r) => r.name).join(', ')}.</div>
        )}
      </section>

      <div className="small muted">
        {cards && d.missing_rates.length > 0 && <>No interest rate set for {d.missing_rates.join(', ')}. If you pay {d.missing_rates.length === 1 ? 'it' : 'them'} in
          full every month there's no interest. Otherwise add the APR on <Link to="/accounts">Accounts</Link> so it's counted. </>}
        Card minimums that your bank doesn't report are estimated (interest plus 1% of the balance, at least $25). Student and auto loan balances
        include interest up to today. To plan paying it all down faster, use the <Link to="/debt/plan">Payoff planner</Link> tab.
      </div>
    </>
  )
}
