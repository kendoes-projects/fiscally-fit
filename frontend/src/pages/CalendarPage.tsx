import { useEffect, useMemo, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { useApp } from '../App'
import { money, money0 } from '../format'
import SafeToSpend from './SafeToSpend'

interface Ev { date: string; name: string; amount: number; kind: 'payday' | 'deposit' | 'bill' | 'subscription' | 'card'; frequency?: string; estimate?: boolean }
interface Cal {
  account?: { id: number; name: string; balance: number; as_of: string | null }
  accounts: { id: number; name: string; balance: number }[]
  today: string; daily_spending: number; threshold: number
  house?: { people: { a: string; b: string }; months: string[]; usual_bills: number; next30?: { bills: number; coming_in: number }
    per_person: Record<'a' | 'b', { name: string; usual_share: number; usual_in: number; gap: number }> }
  events: Ev[]; days: { date: string; balance: number; events: Ev[] }[]
  low: { date: string; balance: number } | null
  dip: { date: string; balance: number; payday: string | null } | null
}

const KIND: Record<Ev['kind'], string> = { payday: 'Payday', deposit: 'Deposit', bill: 'Bill', subscription: 'Subscription', card: 'Card payment' }
const d0 = (s: string) => new Date(s + 'T12:00')
const fmt = (s: string, o: Intl.DateTimeFormatOptions) => d0(s).toLocaleDateString(undefined, o)

/** Bills & paydays: the next 60 days, with the checking balance projected day by day. */
export default function CalendarPage() {
  const { book } = useApp()
  const [c, setC] = useState<Cal | null>(null)
  const [acct, setAcct] = useState<number | null>(null)
  const [line, setLine] = useState('')
  const [error, setError] = useState('')
  const [pick, setPick] = useState<string | null>(null)
  const load = () => api.get<Cal>('/api/calendar', { book, account_id: acct ?? undefined })
    .then((r) => { setC(r); setLine(String(Math.round(r.threshold))) }).catch((e) => setError((e as Error).message))
  useEffect(() => { load() }, [book, acct]) // eslint-disable-line react-hooks/exhaustive-deps

  const saveLine = async () => {
    await api.put('/api/calendar/threshold', { amount: Number(line) || 0, book })
    load()
  }
  const months = useMemo(() => {
    if (!c) return []
    const t = d0(c.today)
    t.setDate(t.getDate() + 1)  // on the last day of a month, start with the next one
    return [0, 1].map((k) => new Date(t.getFullYear(), t.getMonth() + k, 1))
  }, [c])

  if (error) return <><h1>{book === 'house' ? 'House cash forecast' : <>Bills &amp; paydays</>}</h1><div className="error">{error}</div></>
  if (!c) return <><h1>{book === 'house' ? 'House cash forecast' : <>Bills &amp; paydays</>}</h1><div className="muted">Loading…</div></>
  if (!c.account) return <><h1>{book === 'house' ? 'House cash forecast' : <>Bills &amp; paydays</>}</h1><section className="glass card empty">Connect a checking account to see your bills and paydays ahead.</section></>

  const byDay = new Map(c.days.map((d) => [d.date, d]))
  const chart = [{ label: 'Today', balance: c.account.balance }, ...c.days.map((d) => ({ label: fmt(d.date, { month: 'short', day: 'numeric' }), balance: d.balance }))]
  const minBal = Math.min(...chart.map((x) => x.balance))
  const inc = c.events.filter((e) => e.amount > 0).reduce((a, e) => a + e.amount, 0)
  const out = c.events.filter((e) => e.amount < 0).reduce((a, e) => a + e.amount, 0)
  const picked = pick ? byDay.get(pick) : null
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

  return (
    <>
      <div className="toolbar">
        <h1>{book === 'house' ? 'House cash forecast' : <>Bills &amp; paydays</>}</h1>
        {c.accounts.length > 1 && (
          <select aria-label="Account" value={c.account.id} onChange={(e) => setAcct(Number(e.target.value))} style={{ width: 240 }}>
            {c.accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        )}
      </div>

      {book === 'personal' && <SafeToSpend accountId={c.account.id} />}
      {book === 'house' && c.house && (
        <section className="glass card">
          <h2>Who's keeping the House account topped up</h2>
          <div className="small muted" style={{ marginBottom: 6 }}>Average of {c.house.months.join(', ')} from the settle-up: what each person put in vs their share of the bills (usually {money0(c.house.usual_bills)} a month).</div>
          <div className="tiles">
            {(['a', 'b'] as const).map((k) => {
              const p = c.house!.per_person[k]
              return (
                <div key={k} className="glass tile"><span className="label">{p.name}</span>
                  <span className="value">{money0(p.usual_in)}<span className="small muted"> in / mo</span></span>
                  <span className={`sub ${p.gap < -5 ? 'neg' : 'pos'}`}>share {money0(p.usual_share)} · {p.gap < -5 ? `${money0(-p.gap)} short a month` : p.gap > 5 ? `${money0(p.gap)} over a month` : 'even'}</span></div>
              )
            })}
            {c.house.next30 && (
              <div className="glass tile"><span className="label">Next 30 days</span><span className="value">{money0(c.house.next30.bills)}</span>
                <span className={`sub ${c.house.next30.coming_in < c.house.next30.bills ? 'neg' : 'pos'}`}>bills · {money0(c.house.next30.coming_in)} expected in</span></div>
            )}
          </div>
        </section>
      )}

      {c.dip ? (
        <div className="glass banner warn">
          <span><b>{c.account.name} dips to {money0(c.dip.balance)} on {fmt(c.dip.date, { weekday: 'short', month: 'short', day: 'numeric' })}</b>
            {c.dip.payday ? ` before payday on ${fmt(c.dip.payday, { month: 'short', day: 'numeric' })}` : ''}. That's under your {money0(c.threshold)} line.
            Moving a bill's date or some money in before then would cover it.</span>
        </div>
      ) : (
        <div className="small good">Stays above your {money0(c.threshold)} line for the next 60 days. Lowest point: {money0(c.low?.balance ?? 0)} on {c.low ? fmt(c.low.date, { month: 'short', day: 'numeric' }) : '—'}.</div>
      )}

      <div className="tiles">
        <div className="glass tile hero"><span className="label">{c.account.name} now</span><span className="value">{money(c.account.balance)}</span>
          <span className="sub">{c.account.as_of ? `as of ${fmt(c.account.as_of, { month: 'short', day: 'numeric' })}` : 'latest balance'}</span></div>
        <div className="glass tile"><span className="label">Lowest in 60 days</span>
          <span className={'value ' + ((c.low?.balance ?? 0) < c.threshold ? 'up' : '')}>{money0(minBal)}</span>
          <span className="sub">{c.low ? fmt(c.low.date, { weekday: 'short', month: 'short', day: 'numeric' }) : ''}</span></div>
        <div className="glass tile"><span className="label">Coming in · going out</span><span className="value">{money0(inc)} · {money0(Math.abs(out))}</span>
          <span className="sub">plus about {money0(c.daily_spending)}/day everyday spending</span></div>
        <div className="glass tile"><span className="label">Low-balance line</span>
          <span className="value"><input type="number" min={0} step={50} value={line} onChange={(e) => setLine(e.target.value)} onBlur={saveLine}
            onKeyDown={(e) => e.key === 'Enter' && saveLine()} aria-label="Low-balance line" style={{ width: 120 }} /></span>
          <span className="sub">You get a phone alert when it's headed under this</span></div>
      </div>

      <section className="glass card">
        <h2>Projected balance</h2>
        <div style={{ width: '100%', height: 230 }}>
          <ResponsiveContainer>
            <ComposedChart data={chart} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} />
              <XAxis dataKey="label" tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} interval={6} />
              <YAxis tick={{ fill: '#98989f', fontSize: 11 }} axisLine={false} tickLine={false} width={64} tickFormatter={(v: number) => money0(v)} />
              <Tooltip formatter={(v: number) => [money(v), 'Balance']} contentStyle={{ borderRadius: 12 }} />
              <ReferenceLine y={c.threshold} stroke="var(--coral)" strokeDasharray="5 4" label={{ value: 'your line', fill: 'var(--coral)', fontSize: 11, position: 'insideTopRight' }} />
              <Area type="stepAfter" dataKey="balance" stroke="var(--blue)" strokeWidth={2.5} fill="var(--blue)" fillOpacity={0.12} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="cal-months">
        {months.map((m) => {
          const first = (m.getDay() + 6) % 7
          const days = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate()
          return (
            <section key={m.toISOString()} className="glass card">
              <h2>{m.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</h2>
              <div className="cal-grid">
                {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((w) => <div key={w} className="cal-head small muted">{w}</div>)}
                {Array.from({ length: first }, (_, i) => <div key={`e${i}`} />)}
                {Array.from({ length: days }, (_, i) => {
                  const date = iso(new Date(m.getFullYear(), m.getMonth(), i + 1))
                  const day = byDay.get(date)
                  const past = date <= c.today
                  const low = day && day.balance < c.threshold
                  return (
                    <button key={date} type="button" className={'cal-day' + (past ? ' past' : '') + (low ? ' low' : '') + (date === pick ? ' on' : '')}
                      onClick={() => day && setPick(date === pick ? null : date)} disabled={!day}>
                      <span className="cal-num">{i + 1}</span>
                      {day?.events.slice(0, 3).map((e, k) => <span key={k} className={`cal-ev k-${e.kind}`} title={`${e.name} ${money(e.amount)}`}>{e.amount > 0 ? '+' : ''}{money0(e.amount)}</span>)}
                      {day && day.events.length > 3 && <span className="small muted">+{day.events.length - 3}</span>}
                      {day && <span className={'cal-bal' + (low ? ' up' : '')}>{money0(day.balance)}</span>}
                    </button>
                  )
                })}
              </div>
            </section>
          )
        })}
      </div>

      {picked && (
        <section className="glass card">
          <h2>{fmt(picked.date, { weekday: 'long', month: 'long', day: 'numeric' })} · ends at {money(picked.balance)}</h2>
          <div className="list">{picked.events.map((e, i) => <EvRow key={i} e={e} />)}
            {picked.events.length === 0 && <div className="small muted">Just everyday spending (about {money0(c.daily_spending)}).</div>}</div>
        </section>
      )}

      <section className="glass card">
        <h2>Coming up</h2>
        <div className="list">{c.events.map((e, i) => <EvRow key={i} e={e} showDate />)}</div>
        <div className="small muted">Paychecks and bills come from the regular patterns in this account's history. Card payments are estimated at what you owe now,
          then what you usually pay. Typed-in bills from Bills &amp; subscriptions count too. A deposit due on a weekend is shown on the Friday before.</div>
      </section>
    </>
  )
}

function EvRow({ e, showDate }: { e: Ev; showDate?: boolean }) {
  return (
    <div className="item">
      {showDate && <span className="small muted" style={{ width: 92 }}>{fmt(e.date, { weekday: 'short', month: 'short', day: 'numeric' })}</span>}
      <span className={`cal-dot k-${e.kind}`} aria-hidden />
      <span className="smart-who"><b>{e.name}</b><span className="small muted">{KIND[e.kind]}{e.frequency ? ` · ${e.frequency}` : ''}{e.estimate ? ' · estimated' : ''}</span></span>
      <span className={'amt' + (e.amount > 0 ? ' good' : '')} style={{ fontWeight: 600 }}>{e.amount > 0 ? '+' : ''}{money(e.amount)}</span>
    </div>
  )
}
