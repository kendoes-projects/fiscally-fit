import { FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { money, money0 } from '../format'

interface Kind { key: string; label: string; total: number; monthly: number; recent: { date: string; name: string; amount: number }[] }
interface Car {
  vehicle: string; kinds: Kind[]; months: ({ month: string; label: string } & Record<string, number | string>)[]
  total_12: number; monthly: number; months_counted: number; loan_interest: number; loan_principal: number; running_cost: number
  readings: { date: string; miles: number }[]; miles_per_year: number | null; per_mile: number | null; running_per_mile: number | null
  categories: { id: number; name: string; on: boolean }[]; has_loan: boolean; loan_balance: number | null
}
const COLORS: Record<string, string> = { loan: '#3629B7', gas: '#FF9500', insurance: '#0091FF', maintenance: '#FF4267', registration: '#8E8E93', parking: '#34C759', other: '#A9A2F2' }
const day = (s: string) => new Date(s + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

/** Everything the car costs, together: per month and per mile. */
export default function CarPage() {
  const [c, setC] = useState<Car | null>(null)
  const [miles, setMiles] = useState('')
  const [on, setOn] = useState(() => new Date().toISOString().slice(0, 10))
  const [cats, setCats] = useState(false)
  const [name, setName] = useState<string | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.get<Car>('/api/car').then(setC).catch((e) => setError((e as Error).message)) }, [])
  const call = async (p: Promise<Car>) => { setError(''); try { setC(await p) } catch (e) { setError((e as Error).message) } }
  const addReading = (e: FormEvent) => { e.preventDefault(); call(api.post<Car>('/api/car/odometer', { miles: Number(miles.replace(/,/g, '')), date: on })); setMiles('') }

  if (!c) return <><h1>Car</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const total = c.kinds.reduce((a, k) => a + k.total, 0)
  return (
    <>
      <div className="toolbar">
        {name === null
          ? <h1 onClick={() => setName(c.vehicle)} title="Rename" style={{ cursor: 'text' }}>{c.vehicle}</h1>
          : <form onSubmit={(e) => { e.preventDefault(); call(api.put<Car>('/api/car', { name })); setName(null) }} className="form">
              <input autoFocus value={name} onChange={(e) => setName(e.target.value)} onBlur={() => { call(api.put<Car>('/api/car', { name })); setName(null) }} placeholder="e.g. 2019 Honda Civic" /></form>}
        <span className="small muted">last 12 months</span>
      </div>
      {error && <div className="error">{error}</div>}

      <div className="tiles">
        <div className="glass tile hero"><span className="label">Costs you per month</span><span className="value">{money0(c.monthly)}</span>
          <span className="sub">{money0(c.total_12)} over the last {c.months_counted} months</span></div>
        <div className="glass tile"><span className="label">Per mile</span><span className="value">{c.per_mile !== null ? money(c.per_mile) : '—'}</span>
          <span className="sub">{c.per_mile !== null ? 'everything, loan included' : 'add two odometer readings'}</span></div>
        <div className="glass tile"><span className="label">To drive it, per mile</span><span className="value">{c.running_per_mile !== null ? money(c.running_per_mile) : '—'}</span>
          <span className="sub">{c.has_loan ? `not counting the ${money0(c.loan_principal)} that paid down the loan` : 'gas, insurance, upkeep and fees'}</span></div>
        <div className="glass tile"><span className="label">Miles a year</span><span className="value">{c.miles_per_year ? c.miles_per_year.toLocaleString() : '—'}</span>
          <span className="sub">{c.readings.length ? `odometer ${c.readings[0].miles.toLocaleString()} on ${day(c.readings[0].date)}` : 'from your odometer readings'}</span></div>
      </div>

      <section className="glass card">
        <h2>Month by month</h2>
        <div style={{ width: '100%', height: 260 }}>
          <ResponsiveContainer>
            <BarChart data={c.months} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} />
              <XAxis dataKey="label" tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v: string) => v.slice(0, 3)} />
              <YAxis tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} width={60} tickFormatter={(v: number) => money0(v)} />
              <Tooltip formatter={(v: number, n: string) => [money(v), c.kinds.find((k) => k.key === n)?.label ?? n]} contentStyle={{ borderRadius: 12 }} />
              <Legend formatter={(n: string) => c.kinds.find((k) => k.key === n)?.label ?? n} wrapperStyle={{ fontSize: 12 }} />
              {c.kinds.map((k) => <Bar key={k.key} dataKey={k.key} stackId="a" fill={COLORS[k.key]} radius={0} />)}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="row">
        <section className="glass card">
          <h2>Where it goes</h2>
          <div className="list">
            {c.kinds.map((k) => (
              <details key={k.key} className="car-kind">
                <summary className="item">
                  <span className="dot" style={{ background: COLORS[k.key] }} />
                  <span className="smart-who"><b>{k.label}</b><span className="small muted">{money0(k.monthly)}/month · {Math.round((k.total / (total || 1)) * 100)}%</span></span>
                  <span className="amt" style={{ fontWeight: 600 }}>{money(k.total)}</span>
                </summary>
                {k.key === 'loan'
                  ? <div className="small muted car-detail">{c.has_loan ? <>{money(c.loan_interest)} of it was interest; {money(c.loan_principal)} paid down the loan
                      ({money0(c.loan_balance ?? 0)} left). See <Link to="/debt/auto">Auto loan</Link>.</> : 'From your Car payment category.'}</div>
                  : <div className="car-detail">{k.recent.map((r, i) => <div key={i} className="small"><span className="muted">{day(r.date)}</span> · {r.name} · {money(r.amount)}</div>)}</div>}
              </details>
            ))}
            {c.kinds.length === 0 && <div className="small muted">No car spending found in the last 12 months. Pick your car categories below.</div>}
          </div>
          <button className="btn plain small" onClick={() => setCats(!cats)}>{cats ? 'Done' : 'Which categories count'}</button>
          {cats && (
            <div className="car-cats">
              {c.categories.map((x) => (
                <label key={x.id} className="check small"><input type="checkbox" checked={x.on} onChange={() => call(api.put<Car>('/api/car', {
                  categories: c.categories.filter((y) => (y.id === x.id ? !y.on : y.on)).map((y) => y.id) }))} />{x.name}</label>
              ))}
              <div className="small muted">Spending in these is sorted by place: gas stations, repair shops, the RMV, parking and tolls. Auto insurers
                (GEICO, Progressive, Allstate…) are counted wherever they're filed. Loan payments come from the Auto loan tab.</div>
            </div>
          )}
        </section>

        <section className="glass card">
          <h2>Odometer</h2>
          <div className="small muted">Add the miles now and then (an oil change sticker or the dashboard works). Two readings a few weeks apart are enough for per-mile costs.
            It also updates the car in Home info, so mileage-based upkeep stays current.</div>
          <form className="form" onSubmit={addReading}>
            <label className="field">Miles<input inputMode="numeric" value={miles} onChange={(e) => setMiles(e.target.value)} placeholder="38,250" required style={{ width: 120 }} /></label>
            <label className="field">On<input type="date" value={on} onChange={(e) => setOn(e.target.value)} /></label>
            <button className="btn">Add</button>
          </form>
          <div className="list">
            {c.readings.map((r) => (
              <div key={r.date} className="item"><span className="smart-who"><b>{r.miles.toLocaleString()} miles</b><span className="small muted">{day(r.date)}</span></span>
                <button className="btn plain small" onClick={() => call(api.del<Car>(`/api/car/odometer/${r.date}`))}>Remove</button></div>
            ))}
          </div>
        </section>
      </div>
    </>
  )
}
