import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, Debt, Plan } from '../api'
import DebtTabs from '../components/DebtTabs'
import { money, money0 } from '../format'

const PLAN_NAME: Record<string, string> = { minimums: 'Minimum payments only', avalanche: 'Highest interest first', snowball: 'Smallest balance first' }

/** Every card and loan together: how long it takes, and what it costs, to pay them all off with some extra each month. */
export default function PayoffPlanner() {
  const [p, setP] = useState<{ debts: Debt[]; plans: Plan[]; missing_rates: string[] } | null>(null)
  const [extra, setExtra] = useState(() => localStorage.getItem('ledger.payoffExtra') || '200')
  useEffect(() => {
    localStorage.setItem('ledger.payoffExtra', extra)
    const t = setTimeout(() => api.get<{ debts: Debt[]; plans: Plan[]; missing_rates: string[] }>('/api/payoff', { extra: Number(extra) || 0 }).then(setP), 250)
    return () => clearTimeout(t)
  }, [extra])
  const best = p?.plans.filter((x) => x.strategy !== 'minimums').sort((a, b) => a.total_interest - b.total_interest)[0]
  const base = p?.plans.find((x) => x.strategy === 'minimums')
  return (
    <>
      <DebtTabs />
      <div className="toolbar"><h1>Payoff planner</h1></div>
      <div className="small muted">All your cards and loans together. For a single loan in detail (exact daily interest, payments found in your bank,
        a full schedule), use the <Link to="/debt/student">Student loans</Link> or <Link to="/debt/auto">Auto loan</Link> tab.</div>
      <section className="glass card">
        <div className="toolbar">
          <h2>Pay everything off</h2>
          <label className="field" style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>Extra each month
            <input type="number" min={0} step={25} value={extra} onChange={(e) => setExtra(e.target.value)} style={{ width: 110 }} /></label>
        </div>
        {p && p.debts.length === 0 && <div className="muted small">No loans or credit card balances yet. Mark accounts as Loan or Credit card on the <Link to="/accounts">Accounts</Link> page.</div>}
        {p && p.missing_rates.length > 0 && <div className="small up">Add interest rates for {p.missing_rates.join(', ')} on the Accounts page; until then they're treated as 0%.</div>}
        {p && p.debts.length > 0 && (
          <>
            <div className="scroll"><table>
              <thead><tr><th>Debt</th><th className="num">Balance</th><th className="num">Rate</th><th className="num">Minimum</th></tr></thead>
              <tbody>{p.debts.map((d) => <tr key={d.id}><td>{d.name}</td><td className="num">{money(d.balance)}</td><td className="num">{d.apr !== null ? `${d.apr}%` : '—'}</td>
                <td className="num">{money(d.minimum)}{d.minimum_guessed && <span className="muted small"> (est.)</span>}</td></tr>)}</tbody>
            </table></div>
            <div className="split2">
              {p.plans.map((pl) => (
                <div key={pl.strategy} className="sub-card" style={pl === best ? { outline: '2px solid var(--green)' } : undefined}>
                  <b>{PLAN_NAME[pl.strategy]}{pl === best ? ' · best' : ''}</b>
                  <div className="line"><span className="muted">Debt-free</span><span>{pl.debt_free ?? 'not at this rate'}</span></div>
                  <div className="line"><span className="muted">Interest paid</span><span>{money0(pl.total_interest)}</span></div>
                  {pl.strategy !== 'minimums' && base && <div className="line"><span className="muted">Saves vs minimums</span><span className="good">{money0(base.total_interest - pl.total_interest)}</span></div>}
                  <div className="small muted">Order: {pl.order.map((o) => `${o.name}${o.paid_off ? ` (${o.paid_off})` : ''}`).join(' → ')}</div>
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </>
  )
}
