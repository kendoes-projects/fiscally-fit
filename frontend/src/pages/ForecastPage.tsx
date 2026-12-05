import { useEffect, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, Forecast } from '../api'
import { useApp } from '../App'
import { money, money0, signed } from '../format'

const METHOD: Record<string, string> = {
  fixed: 'Fixed — usual amount', seasonal: 'Seasonal — last year, adjusted', average: 'Average of last 12 months',
  occasional: 'One-off — not expected',
  'Usual pattern': 'Usual pattern (rules)', 'Recent average': 'Recent average', 'Seasonal model': 'Seasonal model (Holt-Winters)',
  'Yearly pattern': 'Yearly pattern, all years', 'Learned model': 'Learned model (gradient boosting)',
}

export default function ForecastPage() {
  const { book } = useApp()
  const [f, setF] = useState<Forecast | null>(null)
  const [horizon, setHorizon] = useState(6)
  const [error, setError] = useState('')
  useEffect(() => {
    api.get<Forecast>('/api/forecast', { book, months: horizon }).then(setF).catch((e) => setError(e.message))
  }, [book, horizon])
  const [retraining, setRetraining] = useState(false)
  const retrain = async () => {
    setRetraining(true)
    try { await api.post(`/api/forecast/retrain?book=${book}`); setF(await api.get<Forecast>('/api/forecast', { book, months: horizon })) }
    catch (e) { setError((e as Error).message) } finally { setRetraining(false) }
  }
  if (!f) return <div className="muted">{error || 'Working it out… the first time, the forecast models train on your history, which can take up to a minute.'}</div>

  const next = f.months[0]
  const chart = [
    ...f.history.map((h) => ({ label: h.label, actual: h.spending })),
    ...f.months.map((m) => ({ label: m.label, forecast: m.spending, range: [m.low, m.high] })),
  ] as Record<string, unknown>[]
  // join the actual and forecast lines where they meet
  if (f.history.length) chart[f.history.length - 1].forecast = f.history[f.history.length - 1].spending
  const last = f.months[f.months.length - 1]

  return (
    <>
      <div className="toolbar">
        <h1>Forecast</h1>
        <div className="seg">
          {[3, 6, 12].map((n) => <button key={n} className={horizon === n ? 'on' : ''} onClick={() => setHorizon(n)}>{n} months</button>)}
        </div>
      </div>
      {f.notes.map((n) => <div key={n} className="glass banner warn small">{n}</div>)}

      <div className="tiles">
        <div className="glass tile"><div className="label">Expected spending · {next.label}</div><div className="value">{money0(next.spending)}</div>
          <div className="sub">Likely between {money0(next.low)} and {money0(next.high)}</div></div>
        {book === 'house' && next.share_a !== undefined && <>
          <div className="glass tile"><div className="label">{f.people.a}'s expected share</div><div className="value">{money0(next.share_a)}</div><div className="sub">{next.label}</div></div>
          <div className="glass tile"><div className="label">{f.people.b}'s expected share</div><div className="value">{money0(next.share_b)}</div><div className="sub">{next.label}</div></div>
        </>}
        {book === 'personal' && next.savings !== undefined && <>
          <div className="glass tile"><div className="label">Expected left over · {next.label}</div>
            <div className={'value ' + (next.savings >= 0 ? 'good' : 'up')}>{signed(Math.round(next.savings))}</div>
            <div className="sub">Income about {money0(f.income_per_month)} / month</div></div>
          <div className="glass tile"><div className="label">Projected savings by {last.label}</div>
            <div className={'value ' + ((last.cumulative_savings ?? 0) >= 0 ? 'good' : 'up')}>{signed(Math.round(last.cumulative_savings ?? 0))}</div>
            <div className="sub">If spending follows the forecast</div></div>
        </>}
      </div>

      {f.expensive && <ExpensiveMonths e={f.expensive} />}

      <section className="glass card">
        <h2>Spending: last 12 months and next {horizon}</h2>
        <div style={{ width: '100%', height: 280 }}>
          <ResponsiveContainer>
            <ComposedChart data={chart} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} />
              <XAxis dataKey="label" tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} width={64} tickFormatter={(v: number) => money0(v)} />
              <Tooltip contentStyle={{ background: 'rgba(28,28,30,0.92)', border: '1px solid rgba(255,255,255,0.14)', borderRadius: 12 }}
                formatter={(v: number | number[], name: string) => Array.isArray(v) ? [`${money0(v[0])} – ${money0(v[1])}`, 'Likely range'] : [money(v), name]} />
              <Area dataKey="range" name="Likely range" stroke="none" fill="var(--blue)" fillOpacity={0.15} />
              <Line dataKey="actual" name="Actual" stroke="var(--chart-out)" strokeWidth={3} dot={false} connectNulls={false} />
              <Line dataKey="forecast" name="Forecast" stroke="var(--chart-in)" strokeWidth={3} strokeDasharray="6 5" dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="glass card">
        <h2>Month by month</h2>
        <div className="scroll"><table>
          <thead><tr><th>Month</th><th className="num">Spending</th><th className="num">Range</th>
            {book === 'personal' && f.income_per_month !== null && <><th className="num">Income</th><th className="num">Left over</th><th className="num">Running total</th></>}
            {book === 'house' && <><th className="num">{f.people.a}</th><th className="num">{f.people.b}</th></>}</tr></thead>
          <tbody>{f.months.map((m) => (
            <tr key={m.month}><td>{m.label}</td><td className="num">{money(m.spending)}</td><td className="num muted">{money0(m.low)} – {money0(m.high)}</td>
              {book === 'personal' && f.income_per_month !== null && <><td className="num">{money(m.income)}</td><td className="num">{money(m.savings)}</td><td className="num">{money(m.cumulative_savings)}</td></>}
              {book === 'house' && <><td className="num">{money(m.share_a)}</td><td className="num">{money(m.share_b)}</td></>}</tr>
          ))}</tbody>
        </table></div>
      </section>

      <section className="glass card">
        <h2>By category · {next.label}</h2>
        <div className="scroll"><table>
          <thead><tr><th>Category</th><th>How it's estimated</th><th className="num">Expected</th><th className="num">Range</th>
            {f.learning && <th className="num" title="How far off this method was, on average, predicting your last months in testing">Typical miss</th>}
            <th className="num">Same month last year</th><th className="num">12-month avg</th></tr></thead>
          <tbody>{f.categories.map((c) => (
            <tr key={c.name}><td><span className="dot" style={{ background: c.color }} />{c.name}</td><td className="muted small">{METHOD[c.method] || c.method}</td>
              <td className="num">{money(c.next)}</td><td className="num muted">{money0(c.low)} – {money0(c.high)}</td>
              {f.learning && <td className="num">{c.typical_miss != null ? <>±{money0(c.typical_miss)}
                {c.average_miss != null && c.average_miss > c.typical_miss * 1.05 && <div className="small good">vs ±{money0(c.average_miss)} averaging</div>}</> : '—'}</td>}
              <td className="num">{money(c.last_year_same_month)}</td><td className="num">{money(c.last_12_avg)}</td></tr>
          ))}</tbody>
        </table></div>
      </section>

      {f.learning && (
        <section className="glass card">
          <div className="toolbar"><h2>How the forecast learns</h2>
            <button className="btn plain small" onClick={retrain} disabled={retraining}>{retraining ? 'Training…' : 'Retrain now'}</button></div>
          <div className="small muted">
            For each category, {Object.keys(f.learning.methods).length} methods compete: {Object.entries(f.learning.methods).map(([k, v]) => `${k} (${v})`).join(', ')}.
            Each one predicted your last {f.learning.tested_months} months as if it hadn't seen them yet, and the closest wins for that category.
            {f.learning.improvement_pct !== null && f.learning.improvement_pct > 0 && <> Overall that's about <b>{f.learning.improvement_pct}% closer</b> than a plain average.</>}
            {' '}Trained on {f.learning.months_of_history} months of history in {f.learning.seconds}s,{' '}
            {new Date(f.learning.trained).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}.
            It retrains by itself when your transactions change. Everything runs on your server.
          </div>
        </section>
      )}
    </>
  )
}

function ExpensiveMonths({ e }: { e: NonNullable<Forecast['expensive']> }) {
  const max = Math.max(...e.months.map((m) => m.high), 1)
  const top = new Set(e.top)
  const hist = e.seasonal.filter((s) => s.pct >= 8).slice(0, 3)
  return (
    <section className="glass card">
      <div className="toolbar"><h2>Most expensive months ahead</h2><span className="small muted">next 12 months · average {money0(e.average)}</span></div>
      <div className="exp-months">
        {e.months.map((m) => (
          <div key={m.month} className={'exp-month' + (top.has(m.month) ? ' top' : '')} title={`${m.label}: ${money0(m.low)} – ${money0(m.high)}`}>
            <div className="exp-bar"><i style={{ height: `${(m.spending / max) * 100}%` }} /><b style={{ bottom: `${(m.high / max) * 100}%` }} /></div>
            <span className="small">{m.label.slice(0, 3)}</span>
          </div>
        ))}
      </div>
      <div className="list">
        {e.top.map((ym, i) => {
          const m = e.months.find((x) => x.month === ym)!
          return (
            <div key={ym} className="item">
              <span className="exp-rank">{i + 1}</span>
              <span className="smart-who"><b>{m.label} · about {money0(m.spending)}</b>
                <span className="small muted">{m.vs_average > 0 ? `${money0(m.vs_average)} above your average month` : 'about average'}
                  {m.drivers.length ? ` · ${m.drivers.map((d) => `${d.category} +${money0(d.above_usual)}`).join(', ')}` : ''}</span></span>
              <span className="small muted" style={{ whiteSpace: 'nowrap' }}>{money0(m.low)} – {money0(m.high)}</span>
            </div>
          )
        })}
      </div>
      {hist.length > 0 && <div className="small muted">In past years your priciest months were {hist.map((s) => `${s.month} (+${Math.round(s.pct)}%, ${s.years} yr${s.years === 1 ? '' : 's'})`).join(', ')}.
        A single big month in one year counts for less the further ahead the forecast looks.</div>}
    </section>
  )
}
