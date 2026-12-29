import { FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Trend } from '../components/Charts'
import { money, money0, shortDate } from '../format'
import Growth from './wealth/Growth'

interface Period { start: number; change: number; contributed: number; growth: number; growth_pct: number | null }
interface Inv { id: number; name: string; institution: string | null; tax_type: string | null; tax_label: string; balance: number; as_of: string | null; manual: boolean; periods: Record<string, Period | null> }
interface InvData { accounts: Inv[]; total: number; series: { label: string; total: number | null }[]; tax_types: Record<string, string> }
interface Group { group: string; name: string; accounts: string[]; contributed: number; limit: { limit: number; base: number; catch_up: number; note: string } | null; left: number | null; per_month_to_max: number; over: boolean }
interface TaxData { year: number; years: number[]; limits_known: boolean; accounts: { id: number; name: string; tax_label: string; contributed: number; from_bank: number; typed: boolean }[]; groups: Group[]; age: number | null; months_left: number; deadline_note: string; prefs: Prefs }
interface Prefs { birth_year: number | null; hsa_coverage: string; retire_age: number; return_low: number; return_mid: number; return_high: number; inflation: number; withdrawal: number; monthly_contribution: number | null; retire_spending: number | null; saving_goal_pct: number }
interface Ret { ready: boolean; reason?: string; prefs: Prefs; saved: number; monthly: number; monthly_detected: number; spending: number; spending_detected: number; age: number | null; target: number | null; income: number; saving_pct: number | null
  years?: number; paths?: Record<'low' | 'mid' | 'high', { age: number; value: number }[]>; ends?: Record<'low' | 'mid' | 'high', number>; gap?: number; on_track?: boolean; needed_monthly?: number; income_mid?: number }

export default function Wealth() {
  const [tab, setTab] = useState<'inv' | 'growth' | 'tax' | 'ret'>(() => (localStorage.getItem('ledger.wealthTab') as 'inv' | 'growth' | 'tax' | 'ret') || 'inv')
  const pick = (t: typeof tab) => { setTab(t); try { localStorage.setItem('ledger.wealthTab', t) } catch { /* ignore */ } }
  return (
    <>
      <div className="toolbar">
        <h1>Investments &amp; retirement</h1>
        <div className="seg tabs desk-only" role="tablist">
          {([['inv', 'Investments'], ['growth', 'Growth & returns'], ['tax', 'Roth / 401(k) / HSA'], ['ret', 'Retirement']] as const).map(([k, l]) =>
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => pick(k)}>{l}</button>)}
        </div>
        <select className="phone-only tab-select" aria-label="Section" value={tab} onChange={(e) => pick(e.target.value as typeof tab)}>
          <option value="inv">Investments</option><option value="growth">Growth &amp; returns</option><option value="tax">Roth / 401(k) / HSA</option><option value="ret">Retirement</option>
        </select>
      </div>
      {tab === 'inv' && <Investments />}
      {tab === 'growth' && <Growth />}
      {tab === 'tax' && <TaxAccounts />}
      {tab === 'ret' && <Retirement />}
      <div className="small muted">Estimates to plan with, not investment or tax advice.</div>
    </>
  )
}

function Investments() {
  const [d, setD] = useState<InvData | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.get<InvData>('/api/wealth/investments').then(setD).catch((e) => setError(e.message)) }, [])
  if (error) return <div className="error">{error}</div>
  if (!d) return <div className="muted">Loading…</div>
  if (!d.accounts.length) return (
    <section className="glass card empty">No investment accounts yet. Connect one through SimpleFIN, or add one by hand on
      <Link to="/accounts"> Accounts</Link> (type "Investment") and update its value now and then.</section>
  )
  const p12 = d.accounts.map((a) => a.periods['12m']).filter(Boolean) as Period[]
  return (
    <>
      <div className="tiles">
        <div className="glass tile"><span className="label">Invested</span><span className="value">{money0(d.total)}</span><span className="sub">{d.accounts.length} account{d.accounts.length === 1 ? '' : 's'}</span></div>
        {p12.length > 0 && <>
          <div className="glass tile"><span className="label">You put in</span><span className="value">{money0(p12.reduce((n, p) => n + p.contributed, 0))}</span><span className="sub">last 12 months</span></div>
          <div className="glass tile"><span className="label">Market growth</span><span className={`value ${p12.reduce((n, p) => n + p.growth, 0) >= 0 ? 'pos' : 'neg'}`}>{money0(p12.reduce((n, p) => n + p.growth, 0))}</span><span className="sub">change minus what you put in</span></div>
        </>}
      </div>
      {d.series.some((x) => x.total !== null) && (
        <section className="glass card"><h2>Value over time</h2><Trend data={d.series} lines={[{ key: 'total', name: 'Invested', color: '#7c6cff' }]} /></section>
      )}
      <section className="glass card">
        <h2>Accounts</h2>
        <div className="table-scroll"><table className="table statement-table">
          <thead><tr><th>Account</th><th>Kind</th><th className="num">Value</th><th className="num">Year to date</th><th className="num">12 months</th></tr></thead>
          <tbody>{d.accounts.map((a) => (
            <tr key={a.id}><td>{a.name}<div className="small muted">{a.as_of ? `as of ${shortDate(a.as_of)}` : ''}{a.manual ? ' · entered by hand' : ''}</div></td>
              <td className="small">{a.tax_label}{!a.tax_type && <> · <Link to={`/accounts#acct-${a.id}`}>set</Link></>}</td>
              <td className="num">{money0(a.balance)}</td>
              {(['ytd', '12m'] as const).map((k) => { const p = a.periods[k]; return (
                <td key={k} className="num small">{p ? <><span className={p.growth >= 0 ? 'pos' : 'neg'}>{p.growth >= 0 ? '+' : '−'}{money0(Math.abs(p.growth))}{p.growth_pct !== null ? ` (${p.growth_pct}%)` : ''}</span>
                  <div className="muted">{money0(p.contributed)} put in</div></> : <span className="muted">needs history</span>}</td>) })}
            </tr>))}</tbody>
        </table></div>
        <div className="small muted">Growth = change in value minus money you added. Dividends and interest count as growth. History starts with your first synced or typed balance.</div>
      </section>
    </>
  )
}

function TaxAccounts() {
  const [year, setYear] = useState(new Date().getFullYear())
  const [d, setD] = useState<TaxData | null>(null)
  const [error, setError] = useState('')
  const [edit, setEdit] = useState<Record<number, string>>({})
  const load = () => api.get<TaxData>('/api/wealth/tax', { year }).then(setD).catch((e) => setError(e.message))
  useEffect(() => { load() }, [year]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (id: number) => {
    try { setD(await api.put<TaxData>(`/api/wealth/tax/${id}`, { year, amount: edit[id] === '' ? null : edit[id] })); setEdit((e) => { const n = { ...e }; delete n[id]; return n }) }
    catch (e) { setError((e as Error).message) }
  }
  const pref = async (b: Partial<Prefs>) => { try { await api.put('/api/wealth/prefs', b); load() } catch (e) { setError((e as Error).message) } }
  if (error) return <div className="error">{error}</div>
  if (!d) return <div className="muted">Loading…</div>
  return (
    <>
      <div className="toolbar">
        <div className="seg">{[year - 1, year, year + 1].filter((y) => d.years.includes(y) || y === new Date().getFullYear()).map((y) =>
          <button key={y} className={y === year ? 'on' : ''} onClick={() => setYear(y)}>{y}</button>)}</div>
        <div className="form small">
          <label className="field">Birth year<input type="number" style={{ width: 90 }} defaultValue={d.prefs.birth_year ?? ''} onBlur={(e) => pref({ birth_year: e.target.value === '' ? null : Number(e.target.value) })} /></label>
          <label className="field">HSA coverage<select value={d.prefs.hsa_coverage} onChange={(e) => pref({ hsa_coverage: e.target.value })}><option value="self">Self-only</option><option value="family">Family</option></select></label>
        </div>
      </div>
      {!d.limits_known && <div className="glass banner warn"><span>The IRS hasn't announced {year} limits in Fiscally Fit yet.</span></div>}
      {d.groups.length === 0 ? (
        <section className="glass card empty">Mark your Roth IRA, 401(k) or HSA on <Link to="/accounts">Accounts</Link> (Edit → Tax treatment) to track how close you are to each year's limit.</section>
      ) : (
        <div className="tiles">
          {d.groups.map((g) => (
            <div key={g.group} className="glass tile">
              <span className="label">{g.name}</span>
              <span className="value">{money0(g.contributed)}<span className="small muted"> of {g.limit ? money0(g.limit.limit) : '—'}</span></span>
              {g.limit && <div className="bar" style={{ margin: '6px 0' }}><div style={{ width: `${Math.min(100, g.contributed / g.limit.limit * 100)}%`, background: g.over ? 'var(--coral)' : 'var(--green)' }} /></div>}
              <span className="sub">{g.over ? <span className="neg">Over the limit — talk to your provider about removing the excess</span>
                : g.left ? <>{money0(g.left)} of room left · {money0(g.per_month_to_max)}/mo to max it{year === new Date().getFullYear() ? ` (${d.months_left} mo left)` : ''}</> : 'Maxed out'}</span>
              {g.limit?.catch_up ? <span className="sub">includes {money0(g.limit.catch_up)} catch-up for your age</span> : null}
              <span className="sub muted">{g.limit?.note}</span>
            </div>
          ))}
        </div>
      )}
      {d.accounts.length > 0 && (
        <section className="glass card">
          <h2>Contributions in {year}</h2>
          <div className="list">
            {d.accounts.map((a) => (
              <div key={a.id} className="item" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{ flex: 1 }}>{a.name} <span className="small muted">· {a.tax_label}</span></span>
                <span className="small muted">{a.typed ? 'typed in' : `${money0(a.from_bank)} seen in deposits`}</span>
                <input type="number" step="0.01" style={{ width: 120 }} placeholder={String(a.contributed)} value={edit[a.id] ?? ''} aria-label={`Contributed to ${a.name}`}
                  onChange={(e) => setEdit({ ...edit, [a.id]: e.target.value })} />
                <button className="btn small" disabled={edit[a.id] === undefined} onClick={() => save(a.id)}>Save</button>
              </div>
            ))}
          </div>
          <div className="small muted">401(k) money comes out of your paycheck, so the bank can't see it: type the year-to-date total from your pay stub. Leave a box empty and Save to go back to what the bank shows. {d.deadline_note}</div>
        </section>
      )}
    </>
  )
}

function Retirement() {
  const [r, setR] = useState<Ret | null>(null)
  const [error, setError] = useState('')
  const [form, setForm] = useState<Record<string, string>>({})
  const load = () => api.get<Ret>('/api/wealth/retirement').then((x) => { setR(x); setForm({}) }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  const save = async (e: FormEvent) => {
    e.preventDefault(); setError('')
    try { await api.put('/api/wealth/prefs', Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v === '' ? null : Number(v)]))); load() }
    catch (x) { setError((x as Error).message) }
  }
  if (!r) return error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>
  const p = r.prefs
  const f = (k: keyof Prefs, label: string, hint?: string, w = 90) => (
    <label className="field">{label}<input type="number" step="any" style={{ width: w }} placeholder={hint} value={form[k] ?? (p[k] ?? '').toString()}
      onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></label>
  )
  const chart = r.paths ? r.paths.mid.map((x, i) => ({ age: x.age, low: r.paths!.low[i].value, mid: x.value, high: r.paths!.high[i].value, target: r.target })) : []
  return (
    <>
      {error && <div className="error">{error}</div>}
      <form className="glass card form-row" onSubmit={save}>
        {f('birth_year', 'Birth year')}{f('retire_age', 'Retire at')}
        {f('monthly_contribution', 'Saving / month', `${r.monthly_detected} (seen)`, 130)}
        {f('retire_spending', 'Yearly spending in retirement', `${Math.round(r.spending_detected)} (last 12 mo)`, 170)}
        {f('return_mid', 'Return %')}{f('inflation', 'Inflation %')}{f('withdrawal', 'Withdrawal %')}{f('saving_goal_pct', 'Saving goal % of income', undefined, 150)}
        <button className="btn">Update</button>
      </form>
      {r.saving_pct != null && (
        <div className="tiles"><div className="glass tile"><span className="label">Saving rate</span>
          <span className={`value ${r.saving_pct >= p.saving_goal_pct ? 'pos' : 'neg'}`}>{r.saving_pct}%</span>
          <span className="sub">{r.saving_pct >= p.saving_goal_pct ? '▲' : '▼'} goal {p.saving_goal_pct}% of income · {money0(r.monthly * 12)} of {money0(r.income)} a year</span></div></div>
      )}
      {!r.ready ? <section className="glass card empty">{r.reason}</section> : (
        <>
          <div className="tiles">
            <div className="glass tile"><span className="label">Saved now</span><span className="value">{money0(r.saved)}</span><span className="sub">retirement &amp; investment accounts</span></div>
            <div className="glass tile"><span className="label">At {p.retire_age} (in today's dollars)</span><span className="value">{money0(r.ends!.mid)}</span>
              <span className="sub">{money0(r.ends!.low)} – {money0(r.ends!.high)} at {p.return_low}–{p.return_high}% returns</span></div>
            <div className="glass tile"><span className="label">Goal</span><span className="value">{money0(r.target ?? 0)}</span>
              <span className="sub">{money0(r.spending)}/yr ÷ {p.withdrawal}% withdrawal</span></div>
            <div className="glass tile"><span className="label">{r.on_track ? 'On track' : 'Gap'}</span>
              <span className={`value ${r.on_track ? 'pos' : 'neg'}`}>{r.on_track ? '✓' : money0(r.gap ?? 0)}</span>
              <span className="sub">{r.on_track ? `about ${money0(r.income_mid ?? 0)}/yr to spend` : `save about ${money0(r.needed_monthly ?? 0)}/mo instead of ${money0(r.monthly)}`}</span></div>
          </div>
          <section className="glass card">
            <h2>Growth to {p.retire_age}, in today's dollars</h2>
            <div style={{ width: '100%', height: 280 }}>
              <ResponsiveContainer>
                <LineChart data={chart} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
                  <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} />
                  <XAxis dataKey="age" tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} width={70} tickFormatter={(v: number) => money0(v)} />
                  <Tooltip formatter={(v: number) => money0(v)} labelFormatter={(a) => `Age ${a}`} />
                  <Line dataKey="high" name={`${p.return_high}% return`} stroke="#2fbf71" strokeWidth={2} dot={false} strokeDasharray="4 3" />
                  <Line dataKey="mid" name={`${p.return_mid}% return`} stroke="#7c6cff" strokeWidth={3} dot={false} />
                  <Line dataKey="low" name={`${p.return_low}% return`} stroke="#f5be28" strokeWidth={2} dot={false} strokeDasharray="4 3" />
                  <Line dataKey="target" name="Goal" stroke="#e5484d" strokeWidth={1.5} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="small muted">Grows today's savings plus {money0(r.monthly)}/month at each return rate, minus {p.inflation}% inflation, so every number is in today's money.
              The goal uses the {p.withdrawal}% rule of thumb. Social Security and pensions aren't included.</div>
          </section>
        </>
      )}
    </>
  )
}
