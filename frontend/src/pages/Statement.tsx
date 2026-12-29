import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../App'
import { money, money0, MONTHS } from '../format'

interface Part { name: string; max: number; value: string; points: number | null; goal: string }
interface Odd { id: string; kind: string; why: string; posted: string }
interface Personal {
  book: 'personal'; month: string; label: string; complete: boolean; income: number; spending: number; net: number
  savings_rate: number | null; previous: { income: number; spending: number; savings_rate: number | null }
  usual: { income: number; spending: number }
  categories: { name: string; color?: string; amount: number; previous: number; usual: number }[]
  merchants: { name: string; amount: number }[]
  budgets: { name: string; limit: number; spent: number; kept: boolean; estimated: boolean }[]; budgets_kept: number
  balances: { known: number; accounts: number; net_worth: number | null; net_worth_change: number | null; cash: number; card_debt: number; loans: number; debt_change: number | null }
  unusual: Odd[]; set_asides: { count: number; on_track: number }; uncategorized: number
  health: { score: number | null; parts: Part[]; partial: boolean }
}
interface HouseS {
  book: 'house'; month: string; label: string; complete: boolean; double_count_findings: number
  summary: { total: number; previous_total: number; people: { a: string; b: string }; share: { a: number; b: number }
    contributed: { a: number; b: number }; owed: { a: number; b: number }; bills: { category: string; amount: number; split: string; year_avg?: number }[] }
}

const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
const shiftM = (m: string, n: number) => { const [y, mo] = m.split('-').map(Number); return ym(new Date(y, mo - 1 + n, 1)) }
const delta = (a: number, b: number) => {
  if (!b) return null
  const p = (a - b) / Math.abs(b) * 100
  return Math.abs(p) < 1 ? 'about the same' : `${p > 0 ? '↑' : '↓'} ${Math.abs(p).toFixed(0)}%`
}

export default function Statement() {
  const { book } = useApp()
  const [month, setMonth] = useState(() => { const d = new Date(); return ym(new Date(d.getFullYear(), d.getMonth() - 1, 1)) })
  const [d, setD] = useState<Personal | HouseS | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    setD(null); setError('')
    api.get<Personal | HouseS>('/api/statement', { book, month }).then(setD).catch((e) => setError(e.message))
  }, [book, month])
  const thisMonth = ym(new Date())

  return (
    <>
      <div className="toolbar no-print">
        <h1>Monthly statement</h1>
        <div className="form">
          <div className="pill-nav">
            <button aria-label="Previous month" onClick={() => setMonth(shiftM(month, -1))}>‹</button>
            <span>{MONTHS[Number(month.slice(5)) - 1]} {month.slice(0, 4)}</span>
            <button aria-label="Next month" disabled={month >= thisMonth} onClick={() => setMonth(shiftM(month, 1))}>›</button>
          </div>
          <button className="btn plain" onClick={() => window.print()}>Print / save PDF</button>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      {!d && !error && <div className="muted">Putting the month together…</div>}
      {d && d.book === 'personal' && <PersonalView d={d} />}
      {d && d.book === 'house' && <HouseView d={d} />}
    </>
  )
}

function PersonalView({ d }: { d: Personal }) {
  const h = d.health
  const tone = h.score === null ? '' : h.score >= 75 ? 'pos' : h.score >= 50 ? 'warn-text' : 'neg'
  return (
    <div className="statement">
      <div className="print-only"><h1>{d.label} — monthly statement</h1></div>
      {!d.complete && <div className="small muted">This month isn't over yet: numbers so far.</div>}
      <div className="tiles">
        <div className="glass tile"><span className="label">Income</span><span className="value">{money0(d.income)}</span>
          <span className="sub">{delta(d.income, d.previous.income) ?? '—'} vs last month · usual {money0(d.usual.income)}</span></div>
        <div className="glass tile"><span className="label">Spending</span><span className="value">{money0(d.spending)}</span>
          <span className="sub">{delta(d.spending, d.previous.spending) ?? '—'} vs last month · usual {money0(d.usual.spending)}</span></div>
        <div className="glass tile"><span className="label">Kept</span><span className={`value ${d.net >= 0 ? 'pos' : 'neg'}`}>{d.net < 0 ? '−' : ''}{money0(Math.abs(d.net))}</span>
          <span className="sub">savings rate {d.savings_rate === null ? '—' : `${d.savings_rate.toFixed(0)}%`}{d.previous.savings_rate !== null ? ` (last month ${d.previous.savings_rate.toFixed(0)}%)` : ''}</span></div>
        <div className="glass tile"><span className="label">Net worth</span>
          <span className="value">{d.balances.net_worth === null ? '—' : money0(d.balances.net_worth)}</span>
          <span className="sub">{d.balances.net_worth_change === null ? 'needs balance history' : `${d.balances.net_worth_change >= 0 ? '+' : '−'}${money0(Math.abs(d.balances.net_worth_change))} this month`}</span></div>
      </div>

      <section className="glass card">
        <div className="toolbar" style={{ marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Health score</h2>
          <span className={`health-score ${tone}`}>{h.score ?? '—'}<span className="small muted">/100</span></span>
        </div>
        <div className="health-parts">
          {h.parts.map((p) => (
            <div key={p.name} className={`health-part${p.points === null ? ' muted' : ''}`}>
              <div className="small"><strong>{p.name}</strong> <span className="muted">· {p.value}</span></div>
              <div className="bar"><div style={{ width: `${p.points === null ? 0 : p.points / p.max * 100}%`, background: 'var(--blue-fill, #5b5bf7)' }} /></div>
              <div className="small muted">{p.points === null ? 'not counted' : `${p.points} of ${p.max}`} · goal: {p.goal}</div>
            </div>
          ))}
        </div>
        <div className="small muted">
          Fiscally Fit's own rule of thumb from five parts, not an official measure.{h.partial ? ' Parts with no data are left out and the score is scaled to the rest.' : ''}
        </div>
      </section>

      <section className="glass card">
        <h2>Spending by category</h2>
        <div className="table-scroll"><table className="table statement-table">
          <thead><tr><th>Category</th><th className="num">{d.label.split(' ')[0]}</th><th className="num">Last month</th><th className="num">Usual</th><th className="num">vs usual</th></tr></thead>
          <tbody>
            {d.categories.map((c) => (
              <tr key={c.name}><td><span className="dot" style={{ background: c.color || '#999', marginRight: 6 }} />{c.name}</td>
                <td className="num">{money(c.amount)}</td><td className="num muted">{money0(c.previous || 0)}</td><td className="num muted">{money0(c.usual)}</td>
                <td className={`num small ${c.usual && c.amount > c.usual * 1.15 ? 'neg' : c.usual && c.amount < c.usual * 0.85 ? 'pos' : 'muted'}`}>{delta(c.amount, c.usual) ?? 'new'}</td></tr>
            ))}
          </tbody>
        </table></div>
        {d.uncategorized > 0 && <div className="small warn-text no-print">{d.uncategorized} transactions still need a category. <Link to="/review">Review</Link></div>}
      </section>

      <div className="statement-two">
        <section className="glass card">
          <h2>Budgets · kept {d.budgets_kept} of {d.budgets.length}</h2>
          {d.budgets.length === 0 ? <div className="muted small">No budgets that month.</div> : (
            <div className="list small">
              {d.budgets.sort((a, b) => (b.spent - b.limit) - (a.spent - a.limit)).map((b) => (
                <div key={b.name} className="item" style={{ display: 'flex', gap: 8 }}>
                  <span style={{ flex: 1 }}>{b.kept ? '✓' : '✗'} {b.name}</span>
                  <span className="num">{money0(b.spent)} of {money0(b.limit)}{b.estimated ? '*' : ''}</span>
                  <span className={`num ${b.kept ? 'pos' : 'neg'}`} style={{ minWidth: 90, textAlign: 'right' }}>{b.kept ? `${money0(b.limit - b.spent)} under` : `${money0(b.spent - b.limit)} over`}</span>
                </div>
              ))}
            </div>
          )}
          {d.budgets.some((b) => b.estimated) && <div className="small muted">* limit not saved that month; today's amount used.</div>}
        </section>
        <section className="glass card">
          <h2>Balances &amp; debt</h2>
          {d.balances.known === 0 ? <div className="muted small">Balance history starts with your first bank sync.</div> : (
            <div className="list small">
              <div className="item" style={{ display: 'flex' }}><span style={{ flex: 1 }}>Cash (checking &amp; savings)</span><span className="num">{money0(d.balances.cash)}</span></div>
              <div className="item" style={{ display: 'flex' }}><span style={{ flex: 1 }}>Card balances</span><span className="num">{money0(d.balances.card_debt)}</span></div>
              <div className="item" style={{ display: 'flex' }}><span style={{ flex: 1 }}>Loans</span><span className="num">{money0(d.balances.loans)}</span></div>
              {d.balances.debt_change !== null && <div className="item" style={{ display: 'flex' }}><span style={{ flex: 1 }}>Debt change</span>
                <span className={`num ${d.balances.debt_change <= 0 ? 'pos' : 'neg'}`}>{d.balances.debt_change <= 0 ? '−' : '+'}{money0(Math.abs(d.balances.debt_change))}</span></div>}
            </div>
          )}
          {d.set_asides.count > 0 && <div className="small" style={{ marginTop: 6 }}>Set-asides on track: {d.set_asides.on_track} of {d.set_asides.count}</div>}
        </section>
      </div>

      <div className="statement-two">
        <section className="glass card">
          <h2>Biggest payees</h2>
          <div className="list small">{d.merchants.slice(0, 6).map((m) => (
            <div key={m.name} className="item" style={{ display: 'flex' }}><span style={{ flex: 1 }}>{m.name}</span><span className="num">{money(m.amount)}</span></div>))}</div>
        </section>
        <section className="glass card">
          <h2>Unusual charges</h2>
          {d.unusual.length === 0 ? <div className="small muted">Nothing unusual that month.</div> : (
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{d.unusual.map((u) => <li key={u.id}>{u.why}</li>)}</ul>
          )}
        </section>
      </div>
    </div>
  )
}

function HouseView({ d }: { d: HouseS }) {
  const s = d.summary
  return (
    <div className="statement">
      <div className="print-only"><h1>House — {d.label}</h1></div>
      {!d.complete && <div className="small muted">This month isn't over yet: numbers so far.</div>}
      <div className="tiles">
        <div className="glass tile"><span className="label">House bills</span><span className="value">{money0(s.total)}</span>
          <span className="sub">{delta(s.total, s.previous_total) ?? '—'} vs last month</span></div>
        {(['a', 'b'] as const).map((k) => (
          <div key={k} className="glass tile"><span className="label">{s.people[k]}</span><span className="value">{money0(s.share[k])}</span>
            <span className="sub">share · paid in {money0(s.contributed[k])} · {s.owed[k] > 0.5 ? `owes ${money0(s.owed[k])}` : s.owed[k] < -0.5 ? `is owed ${money0(-s.owed[k])}` : 'square'}</span></div>
        ))}
      </div>
      {d.double_count_findings > 0 && <div className="glass banner warn no-print"><span>The double-count check found {d.double_count_findings} thing{d.double_count_findings === 1 ? '' : 's'} to look at this month.</span><Link className="btn plain" to="/sheet">Spreadsheet</Link></div>}
      <section className="glass card">
        <h2>Bills</h2>
        <div className="table-scroll"><table className="table statement-table">
          <thead><tr><th>Bill</th><th>Split</th><th className="num">Amount</th><th className="num">Year average</th></tr></thead>
          <tbody>{s.bills.map((b) => (
            <tr key={b.category + b.split}><td>{b.category}</td><td className="muted small">{b.split}</td><td className="num">{money(b.amount)}</td>
              <td className="num muted">{b.year_avg ? money0(b.year_avg) : '—'}</td></tr>))}</tbody>
        </table></div>
      </section>
    </div>
  )
}
