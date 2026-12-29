import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import SafeToSpend from './SafeToSpend'
import UnusualCharges from './UnusualCharges'
import { api, BudgetT, HouseMonth, Loan, NetWorth, SeriesPoint, Stats, aiModelFor } from '../api'
import { useApp } from '../App'
import { useLive } from '../live'
import { Donut, Trend } from '../components/Charts'
import CardDeck from '../components/CardDeck'
import GettingStarted from '../components/GettingStarted'
import { Icon } from '../components/Icons'
import { iso, money, money0, parseIso, pctChange, signed, budgetLink } from '../format'

export type Period = 'week' | 'month' | 'year'

export function shift(anchor: Date, period: Period, dir: number): Date {
  const d = new Date(anchor)
  if (period === 'week') d.setDate(d.getDate() + 7 * dir)
  else if (period === 'year') d.setFullYear(d.getFullYear() + dir)
  else d.setMonth(d.getMonth() + dir, 1)
  return d
}

export function periodLabel(s: { start: string; end: string } | null, period: Period, anchor: Date) {
  if (period === 'year') return String(anchor.getFullYear())
  if (period === 'month') return anchor.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
  if (!s) return ''
  const a = parseIso(s.start), b = parseIso(s.end)
  return `${a.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} – ${b.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}`
}

const owes = (n: number) => `${n >= 0 ? 'Still owes' : 'Put in extra'} ${money(Math.abs(n))}`

export default function Dashboard() {
  const { book, people, ai, homeSummary, reviewCount } = useApp()
  const [review, setReview] = useState('')
  const [reviewing, setReviewing] = useState(false)
  const nav = useNavigate()
  const [period, setPeriod] = useState<Period>('month')
  const [anchor, setAnchor] = useState(new Date())
  const [stats, setStats] = useState<Stats | null>(null)
  const [series, setSeries] = useState<SeriesPoint[]>([])
  const [nw, setNw] = useState<NetWorth | null>(null)
  const [loans, setLoans] = useState<Loan[]>([])
  const [houseMonth, setHouseMonth] = useState<HouseMonth | null>(null)
  const [error, setError] = useState('')
  const [budgets, setBudgets] = useState<BudgetT[]>([])

  useLive(useCallback((bg: boolean, current: () => boolean) => {
    const keep = <T,>(set: (v: T) => void) => (v: T) => { if (current()) set(v) }
    api.get<BudgetT[]>('/api/budgets', { book }, bg).then(keep(setBudgets)).catch(() => {})
    api.get<Stats>('/api/stats', { book, period, anchor: iso(anchor) }, bg).then(keep((s) => { setStats(s); setError('') })).catch((e) => { if (!bg && current()) setError(e.message) })
    api.get<SeriesPoint[]>('/api/stats/series', { book, granularity: period === 'week' ? 'week' : 'month', count: 12, anchor: iso(anchor) }, bg).then(keep(setSeries)).catch(() => {})
    if (book === 'house') {
      api.get<HouseMonth>('/api/house/month', { year: anchor.getFullYear(), month: anchor.getMonth() + 1 }, bg).then(keep(setHouseMonth)).catch(() => {})
    }
  }, [book, period, anchor]))

  useEffect(() => {
    if (book === 'personal') {
      api.get<NetWorth>('/api/networth').then(setNw).catch(() => {})
      api.get<Loan[]>('/api/loans').then(setLoans).catch(() => {})
    }
  }, [book])

  useEffect(() => { setReview('') }, [book, anchor])
  const writeReview = async () => {
    setReviewing(true)
    try {
      const r = await api.post<{ text: string }>('/api/ai/review', { book, year: anchor.getFullYear(), month: anchor.getMonth() + 1 })
      setReview(r.text)
    } catch (e) { setReview('') ; setError((e as Error).message) } finally { setReviewing(false) }
  }

  const s = stats
  const change = s ? pctChange(s.spending, s.previous.spending) : null
  const prevWord = period === 'week' ? 'last week' : period === 'year' ? 'last year' : 'last month'

  return (
    <>
      <div className="toolbar">
        <div className="seg">
          {(['week', 'month', 'year'] as Period[]).map((p) => (
            <button key={p} className={period === p ? 'on' : ''} onClick={() => setPeriod(p)}>{p[0].toUpperCase() + p.slice(1)}</button>
          ))}
        </div>
        <div className="pill-nav">
          <button aria-label="Previous" onClick={() => setAnchor(shift(anchor, period, -1))}>‹</button>
          <span>{periodLabel(s, period, anchor)}</span>
          <button aria-label="Next" onClick={() => setAnchor(shift(anchor, period, 1))}>›</button>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      {book === 'personal' && <GettingStarted />}

      {book === 'personal' && period !== 'year' && iso(anchor).slice(0, 7) === iso(new Date()).slice(0, 7) && <>
        <CardDeck />
        <nav className="quick" aria-label="Quick actions">
          <Link to="/transactions?add=1"><span><Icon name="transactions" /></span>Add</Link>
          <Link to="/receipts"><span><Icon name="receipts" /></span>Receipt</Link>
          <Link to="/bills"><span><Icon name="bills" /></span>Bills</Link>
          <Link to="/ask"><span><Icon name="ask" /></span>Ask AI</Link>
        </nav>
      </>}
      {book === 'personal' && nw && nw.series.length > 1 && (() => {
        const last = nw.series[nw.series.length - 1].value ?? 0, before = nw.series[nw.series.length - 2].value ?? 0
        const pct = before ? ((last - before) / Math.abs(before)) * 100 : null
        return (
          <Link to="/statement" className="glass insight">
            <span className="ins-icon" aria-hidden><svg viewBox="0 0 24 24" width="22" height="22"><path d="M12 3a9 9 0 1 0 9 9h-9z" fill="currentColor" opacity=".9" /><path d="M14 2.2V10h7.8A9 9 0 0 0 14 2.2z" fill="currentColor" opacity=".55" /></svg></span>
            <span className="ins-text"><b>Insights</b><span className="small muted">Net worth trend</span></span>
            <span className="ins-sep" aria-hidden />
            <span className="ins-val"><b>{money(nw.total)}</b>
              {pct != null && Math.abs(pct) < 100 && <span className={'small ' + (pct >= 0 ? 'good' : 'up')}>{pct >= 0 ? '+' : ''}{pct.toFixed(1)}% <span className="muted">vs last month</span></span>}</span>
          </Link>
        )
      })()}
      {book === 'house' && (homeSummary.overdue > 0 || homeSummary.shopping > 0) && (
        <div className="glass banner info">
          <span>
            {homeSummary.overdue > 0 && <>{homeSummary.overdue} upkeep task{homeSummary.overdue > 1 ? 's' : ''} overdue. </>}
            {homeSummary.shopping > 0 && <>{homeSummary.shopping} thing{homeSummary.shopping > 1 ? 's' : ''} on the shopping list.</>}
          </span>
          <span className="form">
            {homeSummary.overdue > 0 && <Link className="btn plain" style={{ display: 'grid', placeItems: 'center' }} to="/upkeep">Upkeep</Link>}
            {homeSummary.shopping > 0 && <Link className="btn plain" style={{ display: 'grid', placeItems: 'center' }} to="/supplies">Shopping list</Link>}
          </span>
        </div>
      )}
      {reviewCount[book] > 0 && (
        <div className="glass banner info">
          <span>{reviewCount[book]} new transaction{reviewCount[book] > 1 ? 's' : ''} to review.</span>
          <Link className="btn" style={{ display: 'grid', placeItems: 'center' }} to="/review">Review</Link>
        </div>
      )}
      {book === 'personal' && period === 'month' && <SafeToSpend compact />}
      {period === 'month' && <UnusualCharges book={book} />}
      {s && s.uncategorized > 0 && (
        <div className="glass banner warn">
          <span>{s.uncategorized} transaction{s.uncategorized > 1 ? 's' : ''} in this period need a category.</span>
          <Link className="btn plain" style={{ display: 'grid', placeItems: 'center' }} to="/transactions?uncategorized=1">Categorize</Link>
        </div>
      )}

      {book === 'house' && houseMonth && period === 'month' ? (
        <div className="tiles">
          <div className="glass tile hero"><div className="label">House total</div><div className="value">{money(houseMonth.total)}</div>
            <div className="sub">{pctChange(houseMonth.total, houseMonth.previous_total) ?? '—'} vs last month</div></div>
          <div className="glass tile"><div className="label">{people.a}'s share</div><div className="value">{money(houseMonth.share.a)}</div>
            <div className="sub">{owes(houseMonth.owed.a)}</div></div>
          <div className="glass tile"><div className="label">{people.b}'s share</div><div className="value">{money(houseMonth.share.b)}</div>
            <div className="sub">{owes(houseMonth.owed.b)}</div></div>
        </div>
      ) : s && (
        <div className="tiles">
          <div className="glass tile hero"><div className="label">Spent</div><div className="value">{money0(s.spending)}</div>
            <div className={'sub' + (change?.startsWith('▲') ? ' up' : '')}>{change ? `${change} vs ${prevWord}` : '—'}</div></div>
          {book === 'personal' && <div className="glass tile"><div className="label">Income</div><div className="value">{money0(s.income)}</div>
            <div className="sub">{s.transaction_count} transactions</div></div>}
          {book === 'personal' && <div className="glass tile"><div className="label">Net</div>
            <div className={'value ' + (s.net >= 0 ? 'good' : 'up')}>{signed(Math.round(s.net))}</div>
            <div className="sub">{s.income > 0 ? `Kept ${Math.round((s.net / s.income) * 100)}% of income` : '—'}</div></div>}
          {book === 'personal' ? (
            <div className="glass tile"><div className="label">Savings rate</div>
              <div className={'value ' + (s.savings_rate == null ? '' : s.savings_rate >= 0 ? 'good' : 'up')}>{s.savings_rate == null ? '—' : `${s.savings_rate}%`}</div>
              <div className="sub spark">{s.savings_trend?.map((p) => (
                <span key={p.label} title={`${p.label}: ${p.rate == null ? 'no income' : p.rate + '%'}`}
                  style={{ height: `${Math.max(3, Math.min(100, Math.abs(p.rate ?? 0)))}%`, background: (p.rate ?? 0) >= 0 ? 'var(--green)' : 'var(--red)', opacity: p.rate == null ? 0.25 : 1 }} />
              ))}<span className="muted small">last 6 months</span></div></div>
          ) : (
            <div className="glass tile"><div className="label">Joint account</div><div className="value">{money0(s.joint_balance ?? 0)}</div>
              <div className={'sub' + ((s.kept ?? 0) < 0 ? ' up' : '')}>{(s.kept ?? 0) >= 0 ? `${money0(s.kept ?? 0)} kept` : `${money0(-(s.kept ?? 0))} more out than in`} this {period}</div></div>
          )}
        </div>
      )}

      {s && period !== 'year' && (() => {
        const base = s.previous.to_date ?? s.previous.spending
        if (!base || base < 20 || s.spending <= 0) return null
        const ratio = s.spending / base
        const pct = Math.round((ratio - 1) * 100)
        const soFar = s.previous.to_date != null
        const down = pct <= -5, up = pct >= 10
        if (!down && !up) return null
        return (
          <div className={'glass cheer ' + (down ? 'good' : 'watch')}>
            <span className="ring" style={{ ['--p' as string]: `${Math.min(100, Math.round(ratio * 100))}` }} aria-hidden>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                {down ? <><path d="M4 20l6-9 4 5 2-3 4 7z" /><path d="M14 4v6M14 4l4 1.5-4 1.5" /></> : <><path d="M12 9v4" /><path d="M12 17h.01" /><circle cx="12" cy="12" r="9" /></>}</svg>
            </span>
            <span className="ins-sep" aria-hidden />
            <span>{down
              ? <>Your spending is down <b>{Math.abs(pct)}%</b> from {soFar ? `this point ${prevWord}` : prevWord}. Nice work!</>
              : <>Spending is <b>{pct}%</b> higher than {soFar ? `this point ${prevWord}` : prevWord}. <Link to="/budgets">Check budgets →</Link></>}</span>
          </div>
        )
      })()}

      {ai?.ready?.review && period === 'month' && (
        <section className="glass card">
          <div className="toolbar"><h2>Month in review</h2>
            <button className="btn plain small" onClick={writeReview} disabled={reviewing}>{reviewing ? 'Writing…' : review ? 'Rewrite' : 'Write it'}</button></div>
          {review ? <div style={{ whiteSpace: 'pre-wrap' }}>{review}</div> : <div className="muted small">A short summary of this month, written by {aiModelFor(ai, 'review')} from your totals.</div>}
        </section>
      )}

      {budgets.length > 0 && period === 'month' && (
        <section className="glass card">
          <div className="toolbar"><h2>Budgets this month</h2><Link to="/budgets" className="small">All budgets →</Link></div>
          <div className="budget-strip">
            {[...budgets].sort((a, b) => b.pct - a.pct).slice(0, 6).map((b) => (
              <Link key={b.id} to={budgetLink(b)} className="budget-link" title={`See ${b.name} transactions this month`}>
                <div className="line small"><span>{b.name}</span><span className={b.state === 'over' ? 'up' : b.state === 'ok' ? 'muted' : 'warn-text'}>{money0(b.spent)} / {money0(b.amount)}</span></div>
                <div className="bar"><div style={{ width: `${Math.min(100, b.pct)}%`, background: b.state === 'over' ? 'var(--red)' : b.state === 'ok' ? 'var(--green)' : 'var(--orange)' }} /></div>
              </Link>
            ))}
          </div>
        </section>
      )}

      <div className="row">
        <section className="glass card">
          <h2>Where it went</h2>
          {s && <Donut data={s.by_category} total={s.spending} label="Spent"
            onPick={(name) => nav(`/transactions?category=${encodeURIComponent(name)}&start=${s.start}&end=${s.end}`)} />}
        </section>
        <section className="glass card wide">
          <div className="toolbar"><h2>{book === 'personal' ? 'Income vs spending' : 'House spending'} · last 12 {period === 'week' ? 'weeks' : 'months'}</h2></div>
          <Trend data={series} lines={book === 'personal'
            ? [{ key: 'income', name: 'Income', color: 'var(--chart-in)' }, { key: 'spending', name: 'Spending', color: 'var(--chart-out)', area: true }]
            : [{ key: 'spending', name: 'Spending', color: 'var(--chart-out)', area: true }]} peak="spending" />
        </section>
      </div>

      {s && s.top_merchants.length > 0 && (
        <section className="glass card">
          <h2>Top places</h2>
          <div className="list">
            {s.top_merchants.map((m) => (
              <div className="item" key={m.name}><span style={{ flex: 1 }}>{m.name}</span><span>{money(m.amount)}</span></div>
            ))}
          </div>
        </section>
      )}

      {book === 'personal' && nw && (
        <div className="row">
          <section className="glass card">
            <div className="toolbar"><h2>Net worth</h2><span style={{ fontSize: 26, fontWeight: 700 }}>{money0(nw.total)}</span></div>
            <div className="list small">
              <div className="item"><span style={{ flex: 1 }}>Checking &amp; savings</span><span>{money(nw.cash)}</span></div>
              <div className="item"><span style={{ flex: 1 }}>Investments</span><span>{money(nw.investments)}</span></div>
              <div className="item"><span style={{ flex: 1 }}>Credit cards</span><span className={nw.credit < 0 ? 'up' : ''}>{money(nw.credit)}</span></div>
              <div className="item"><span style={{ flex: 1 }}>Loans</span><span className={nw.loans < 0 ? 'up' : ''}>{money(nw.loans)}</span></div>
            </div>
            {nw.series.filter((p) => p.value !== null).length > 1
              ? <Trend data={nw.series} lines={[{ key: 'value', name: 'Net worth', color: 'var(--chart-line)', area: true }]} height={170} />
              : <div className="small muted">The trend line starts once there are balances from two months.</div>}
          </section>
          <section className="glass card">
            <h2>Loans</h2>
            {loans.length === 0 && <div className="muted small">No loans yet. Add one on the Accounts page, or mark a synced account as a loan.</div>}
            {loans.map((l) => (
              <div key={l.id} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div className="toolbar small"><span>{l.name}{l.interest_rate !== null ? ` · ${l.interest_rate}%` : ''}</span><span>{money(l.balance)} left</span></div>
                {l.paid_pct !== null && <div className="bar"><div style={{ width: `${l.paid_pct}%` }} /></div>}
                <div className="muted small">
                  {l.paid_pct !== null ? `${l.paid_pct}% paid` : 'Add the original amount to see progress'}
                  {l.payoff ? ` · est. payoff ${l.payoff} at ${money0(l.monthly_payment)}/mo` : ''}
                </div>
              </div>
            ))}
            <Link to="/accounts" className="small">+ Add loan or investment</Link>
          </section>
        </div>
      )}
    </>
  )
}
