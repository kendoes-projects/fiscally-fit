import { useEffect, useState } from 'react'
import { api } from '../api'
import { Trend } from '../components/Charts'
import { money0 } from '../format'

interface Item { kind: string; label: string; amount: number | string; start: number | string; months: number | string | null; pct?: boolean; apr?: number | string; category?: string | null }
interface Sim { series: { label: string; cash: number; debt: number; net: number }[]; interest: number; debt_free: string | null }
interface Result { baseline: Base; as_is: Sim; scenario: Sim; difference: { cash: number; debt: number; net: number; interest: number }; months: number }
interface Base { income: number; spending: number; cash: number; debt_payments: number; categories: Record<string, number>; debts: { name: string; balance: number; apr: number; payment: number; assumed?: boolean }[] }
interface Saved { id: number; name: string; items: Item[] }

const KINDS: Record<string, [string, string]> = {
  income: ['Income changes', 'per month (negative for a pay cut)'], spend: ['Spending changes', 'per month (negative to cut)'],
  one_time: ['One-time cost', 'once'], extra_debt: ['Extra debt payment', 'per month, highest APR first'], new_debt: ['New loan', 'amount borrowed'],
}
const blank = (kind: string): Item => ({ kind, label: '', amount: '', start: 0, months: '', apr: kind === 'new_debt' ? 7 : '' })
const last = <T,>(a: T[]) => a[a.length - 1]
const mlab = (m: string | null) => m ? new Date(Number(m.slice(0, 4)), Number(m.slice(5)) - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' }) : 'not within this view'

export default function Scenarios() {
  const [items, setItems] = useState<Item[]>([blank('extra_debt')])
  const [months, setMonths] = useState(24)
  const [res, setRes] = useState<Result | null>(null)
  const [saved, setSaved] = useState<Saved[]>([])
  const [name, setName] = useState('')
  const [sid, setSid] = useState<number | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.get<{ saved: Saved[] }>('/api/scenarios').then((r) => setSaved(r.saved)).catch(() => {}) }, [])
  const run = async () => {
    setError('')
    try { setRes(await api.post<Result>('/api/scenarios/run', { items: items.filter((i) => i.amount !== '' && Number(i.amount) !== 0), months })) }
    catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { run() }, [months]) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (i: number, patch: Partial<Item>) => setItems(items.map((x, k) => (k === i ? { ...x, ...patch } : x)))
  const save = async () => {
    try { const r = await api.post<{ saved: Saved[] }>('/api/scenarios', { id: sid ?? undefined, name: name || 'What if', items }); setSaved(r.saved); if (!sid) setSid(r.saved[r.saved.length - 1].id) }
    catch (e) { setError((e as Error).message) }
  }
  const load = (s: Saved) => { setItems(s.items.map((i) => ({ ...i, months: i.months ?? '' }))); setName(s.name); setSid(s.id); setTimeout(run, 0) }
  const del = async (s: Saved) => { const r = await api.del<{ saved: Saved[] }>(`/api/scenarios/${s.id}`); setSaved(r.saved); if (sid === s.id) setSid(null) }
  const chart = res ? res.as_is.series.map((a, i) => ({ label: a.label, as_is: a.net, scenario: res.scenario.series[i].net })) : []
  return (
    <>
      <div className="toolbar">
        <h1>What if…</h1>
        <div className="seg">{[12, 24, 36, 60].map((n) => <button key={n} className={months === n ? 'on' : ''} onClick={() => setMonths(n)}>{n} mo</button>)}</div>
      </div>
      {saved.length > 0 && (
        <div className="form small">Saved: {saved.map((s) => (
          <span key={s.id} className="room-move"><button className="btn plain small" onClick={() => load(s)}>{s.name}</button>
            <button className="btn plain small" aria-label={`Delete ${s.name}`} onClick={() => del(s)}>×</button></span>))}</div>
      )}
      <section className="glass card">
        <h2>Changes</h2>
        <div className="list">
          {items.map((it, i) => (
            <div key={i} className="item form scen-row">
              <select value={it.kind} onChange={(e) => set(i, { ...blank(e.target.value), label: it.label })}>
                {Object.entries(KINDS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
              <input placeholder="Name (optional)" value={it.label} onChange={(e) => set(i, { label: e.target.value })} style={{ width: 150 }} />
              <label className="field">$<input type="number" step="any" value={it.amount} onChange={(e) => set(i, { amount: e.target.value })} style={{ width: 100 }} /></label>
              <span className="small muted">{KINDS[it.kind][1]}</span>
              {it.kind === 'spend' && res && (
                <select value={it.category ?? ''} onChange={(e) => set(i, { category: e.target.value || null })} title="Leave on 'all spending' for a flat amount">
                  <option value="">all spending</option>{Object.keys(res.baseline.categories).map((c) => <option key={c} value={c}>{c}</option>)}</select>
              )}
              {it.kind === 'spend' && <label className="small sts-check"><input type="checkbox" checked={!!it.pct} onChange={(e) => set(i, { pct: e.target.checked })} /> %</label>}
              <label className="field small">starts in<input type="number" min={0} value={it.start} onChange={(e) => set(i, { start: e.target.value })} style={{ width: 60 }} /> mo</label>
              {it.kind !== 'one_time' && <label className="field small">{it.kind === 'new_debt' ? 'paid over' : 'for'}<input type="number" min={1} placeholder={it.kind === 'new_debt' ? '60' : 'ever'} value={it.months ?? ''} onChange={(e) => set(i, { months: e.target.value })} style={{ width: 60 }} /> mo</label>}
              {it.kind === 'new_debt' && <label className="field small">APR<input type="number" step="any" value={it.apr ?? ''} onChange={(e) => set(i, { apr: e.target.value })} style={{ width: 60 }} />%</label>}
              <button className="btn plain small" onClick={() => setItems(items.filter((_, k) => k !== i))} aria-label="Remove">×</button>
            </div>
          ))}
        </div>
        <div className="form">
          <button className="btn plain small" onClick={() => setItems([...items, blank('spend')])}>+ Add a change</button>
          <button className="btn" onClick={run}>See the difference</button>
          <input placeholder="Name this what-if" value={name} onChange={(e) => setName(e.target.value)} style={{ width: 180 }} />
          <button className="btn plain" onClick={save}>{sid ? 'Update saved' : 'Save'}</button>
        </div>
        {error && <div className="error">{error}</div>}
      </section>
      {res && (
        <>
          <div className="tiles">
            <div className="glass tile"><span className="label">Cash in {months} mo</span><span className={`value ${res.difference.cash >= 0 ? 'pos' : 'neg'}`}>{res.difference.cash >= 0 ? '+' : '−'}{money0(Math.abs(res.difference.cash))}</span>
              <span className="sub">{money0(last(res.scenario.series).cash)} vs {money0(last(res.as_is.series).cash)} as things are</span></div>
            <div className="glass tile"><span className="label">Debt in {months} mo</span><span className={`value ${res.difference.debt <= 0 ? 'pos' : 'neg'}`}>{res.difference.debt <= 0 ? '−' : '+'}{money0(Math.abs(res.difference.debt))}</span>
              <span className="sub">{money0(last(res.scenario.series).debt)} vs {money0(last(res.as_is.series).debt)}</span></div>
            <div className="glass tile"><span className="label">Interest</span><span className={`value ${res.difference.interest <= 0 ? 'pos' : 'neg'}`}>{res.difference.interest <= 0 ? '−' : '+'}{money0(Math.abs(res.difference.interest))}</span>
              <span className="sub">{money0(res.scenario.interest)} vs {money0(res.as_is.interest)}</span></div>
            <div className="glass tile"><span className="label">Debt-free</span><span className="value" style={{ fontSize: 20 }}>{mlab(res.scenario.debt_free)}</span>
              <span className="sub">as things are: {mlab(res.as_is.debt_free)}</span></div>
          </div>
          <section className="glass card">
            <h2>Net worth from here (cash minus debt)</h2>
            <Trend data={chart} lines={[{ key: 'as_is', name: 'As things are', color: '#8a8aa0' }, { key: 'scenario', name: 'What if', color: '#7c6cff' }]} />
            <div className="small muted">
              Starts from your last 3 months: {money0(res.baseline.income)}/mo in, {money0(res.baseline.spending)}/mo spent, {money0(res.baseline.cash)} in checking &amp; savings,
              debts {res.baseline.debts.map((d) => `${d.name} ${money0(d.balance)} at ${d.apr}%${d.assumed ? ' (paid in full assumed)' : ''}`).join(', ') || 'none'}.
              Paid-off debts' payments roll to the next debt. Investments aren't included.
            </div>
          </section>
        </>
      )}
    </>
  )
}
