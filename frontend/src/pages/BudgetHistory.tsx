import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { money, money0, budgetLink, MONTHS } from '../format'

interface Cell { month: string; limit: number; spent: number; from_house: number; pct: number | null; kept: boolean; current: boolean; plan: string; estimated?: boolean; refund?: boolean }
interface Row {
  id: number; name: string; color: string; category_id: number | null; cells: Cell[]
  kept: number; judged: number; streak: number; over_total: number; under_total: number; avg_spent: number
}
interface Month { month: string; current: boolean; limit: number; spent: number; kept: number; count: number }
interface History { months: Month[]; budgets: Row[] }

const label = (m: string, long = false) => {
  const [y, mo] = m.split('-').map(Number)
  return long ? `${MONTHS[mo - 1]} ${y}` : `${MONTHS[mo - 1].slice(0, 3)}${mo === 1 ? ` '${String(y).slice(2)}` : ''}`
}
const day = (m: string) => { const [y, mo] = m.split('-').map(Number); return new Date(y, mo - 1, 1) }
const tone = (c: Cell) => !c.limit ? 'none' : c.current ? 'now' : c.spent <= c.limit * 0.9 ? 'good' : c.spent <= c.limit ? 'close' : c.spent <= c.limit * 1.25 ? 'over' : 'way'

export default function BudgetHistory({ book }: { book: string }) {
  const [months, setMonths] = useState(12)
  const [data, setData] = useState<History | null>(null)
  const [pick, setPick] = useState<string | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    setData(null)
    api.get<History>('/api/budgets/history', { book, months }).then((h) => {
      setData(h)
      const past = h.months.filter((m) => !m.current)
      setPick((p) => p && h.months.some((m) => m.month === p) ? p : (past[past.length - 1]?.month ?? null))
    }).catch((e) => setError(e.message))
  }, [book, months])

  if (error) return <div className="error">{error}</div>
  if (!data) return <div className="muted">Adding up past months…</div>
  if (!data.budgets.length) return <div className="glass card empty">No budgets yet, so there's nothing to look back on.</div>

  const past = data.months.filter((m) => !m.current)
  const keptAll = past.reduce((n, m) => n + m.kept, 0), judgedAll = past.reduce((n, m) => n + m.count, 0)
  const underMonths = past.filter((m) => m.spent <= m.limit).length
  const maxBar = Math.max(1, ...data.months.map((m) => Math.max(m.spent, m.limit)))
  const sel = data.months.find((m) => m.month === pick)
  const selIdx = data.months.findIndex((m) => m.month === pick)
  const selRows = sel ? data.budgets.filter((r) => r.category_id !== null).map((r) => ({ r, c: r.cells[selIdx] }))
    .filter((x) => x.c && x.c.limit).sort((a, b) => (b.c.spent - b.c.limit) - (a.c.spent - a.c.limit)) : []

  return (
    <>
      <section className="glass card">
        <div className="toolbar" style={{ marginBottom: 6 }}>
          <div>
            <h2 style={{ margin: 0 }}>How you did</h2>
            <div className="small muted">
              Kept {keptAll} of {judgedAll} budget-months ({judgedAll ? Math.round(keptAll / judgedAll * 100) : 0}%) ·
              stayed under the total in {underMonths} of {past.length} month{past.length === 1 ? '' : 's'}
            </div>
          </div>
          <div className="seg">
            {[6, 12, 24].map((n) => <button key={n} className={months === n ? 'on' : ''} onClick={() => setMonths(n)}>{n} mo</button>)}
          </div>
        </div>
        <div className="bh-bars" role="list">
          {data.months.map((m) => (
            <button key={m.month} role="listitem" className={`bh-bar${m.month === pick ? ' sel' : ''}${m.current ? ' now' : ''}`}
              onClick={() => setPick(m.month)}
              title={`${label(m.month, true)}: ${money(m.spent)} of ${money(m.limit)} · kept ${m.kept} of ${m.count}${m.current ? ' (so far)' : ''}`}>
              <span className="bh-track">
                <span className="bh-limit" style={{ bottom: `${m.limit / maxBar * 100}%` }} />
                <span className={`bh-fill ${m.current ? 'now' : m.spent <= m.limit ? 'good' : 'over'}`} style={{ height: `${m.spent / maxBar * 100}%` }} />
              </span>
              <span className="small">{label(m.month)}</span>
              <span className="small muted">{m.count ? `${m.kept}/${m.count}` : ''}</span>
            </button>
          ))}
        </div>
        <div className="small muted">Bars are what you spent in your budgeted categories; the line is what you'd budgeted. Click a month for details.</div>
      </section>

      {sel && (
        <section className="glass card">
          <div className="toolbar" style={{ marginBottom: 4 }}>
            <h2 style={{ margin: 0 }}>{label(sel.month, true)}{sel.current ? ' (so far)' : ''}</h2>
            <strong className={sel.spent <= sel.limit ? 'pos' : 'neg'}>
              {money(sel.spent)} <span className="small muted">of {money(sel.limit)}</span>
            </strong>
          </div>
          <div className="small muted" style={{ marginBottom: 6 }}>
            {sel.current ? `${sel.kept} of ${sel.count} still under so far.`
              : `Kept ${sel.kept} of ${sel.count}. ${sel.spent <= sel.limit ? `${money(sel.limit - sel.spent)} under overall.` : `${money(sel.spent - sel.limit)} over overall.`}`}
          </div>
          <div className="list">
            {selRows.map(({ r, c }) => (
              <Link key={r.id} className="item bh-item" to={budgetLink(r, day(sel.month))}>
                <span className="dot" style={{ background: r.color }} />
                <span style={{ flex: 1 }}>{r.name}{c.plan && <span className="small muted"> · {c.plan}</span>}
                  {c.from_house > 0 && <span className="small muted"> · incl. {money(c.from_house)} House share</span>}</span>
                <span className="bh-mini"><span className={`bh-mini-fill t-${tone(c)}`} style={{ width: `${Math.min(100, c.spent / c.limit * 100)}%` }} /></span>
                <span className="num" style={{ minWidth: 150, textAlign: 'right' }}>{money(c.spent)} <span className="small muted">of {money0(c.limit)}</span></span>
                <span className={`small num ${c.spent > c.limit ? 'neg' : 'pos'}`} style={{ minWidth: 90, textAlign: 'right' }}>
                  {c.spent > c.limit ? `${money(c.spent - c.limit)} over` : `${money(c.limit - c.spent)} left`}
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="glass card" style={{ padding: 0 }}>
        <div className="scroll">
          <table className="sheet bh-table">
            <thead><tr><th className="sticky">Budget</th>
              {data.months.map((m) => <th key={m.month} className={`num${m.month === pick ? ' bh-sel' : ''}`}
                onClick={() => setPick(m.month)} style={{ cursor: 'pointer' }}>{label(m.month)}</th>)}
              <th className="num">Kept</th><th className="num">Avg</th><th className="num">Net</th></tr></thead>
            <tbody>
              {data.budgets.map((r) => (
                <tr key={r.id}>
                  <td className="sticky"><span className="dot" style={{ background: r.color, marginRight: 6 }} />{r.name}
                    <div className="small muted">{money0(r.cells[r.cells.length - 1]?.limit ?? 0)}/mo{r.streak >= 2 ? ` · ${r.streak} months in a row` : ''}</div></td>
                  {r.cells.map((c) => (
                    <td key={c.month} className={`num bh-cell t-${tone(c)}`}>
                      <Link to={budgetLink(r, day(c.month))} title={`${r.name}, ${label(c.month, true)}: ${c.refund ? `${money(-c.spent)} more refunded than spent` : `${money(c.spent)} of ${money(c.limit)}`}${c.pct !== null && !c.refund ? ` (${Math.round(c.pct)}%)` : ''}${c.estimated ? ' · limit estimated from today\'s amount' : ''}`}>
                        {c.refund ? <>{money0(-c.spent)} <span className="small">back</span></> : c.spent ? money0(c.spent) : '–'}{c.estimated && c.limit ? <sup title="Limit not saved for this month: using today's amount">*</sup> : null}
                      </Link>
                    </td>
                  ))}
                  <td className="num"><strong>{r.kept}</strong><span className="small muted">/{r.judged}</span></td>
                  <td className="num">{money0(r.avg_spent)}</td>
                  <td className={`num ${r.over_total > r.under_total ? 'neg' : 'pos'}`}>
                    {r.under_total - r.over_total >= 0 ? '+' : '−'}{money0(Math.abs(r.under_total - r.over_total))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <div className="small muted">
        Green: under 90% · yellow: 90–100% · orange: up to 25% over · red: more than 25% over. Net adds up what was left in kept months
        minus what went over. Limits are saved each month from now on; older months use your budget plan stage when there is one.
        Click any amount to see those transactions. "back" = more refunded than spent that month. * = that month's
        limit wasn't saved (months before this update), so today's amount is used.
      </div>
    </>
  )
}
