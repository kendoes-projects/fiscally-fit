import { FormEvent, useCallback, useEffect, useState } from 'react'
import { money, MONTHS } from '../format'

interface Share {
  label: string; can_edit: boolean; people: { a: string; b: string }; year: number; month: number
  this_month: { total: number; share: { a: number; b: number }; contributed: { a: number; b: number }; owed: { a: number; b: number }
    bills: { name: string; amount: number; split: string; a: number; b: number }[] }
  last_month: { year: number; month: number; total: number; share: { a: number; b: number }; owed: { a: number; b: number } }
  shopping: { id: number; name: string; quantity: number; unit: string | null; photo_url: string | null }[]
  chores: { id: number; name: string; status: string; days_left: number; next_due: string }[]
}

async function call(url: string, body?: unknown) {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) })
  if (!res.ok) throw new Error((await res.json()).detail ?? 'Something went wrong')
}

export default function SharePage({ token }: { token: string }) {
  const [d, setD] = useState<Share | null>(null)
  const [error, setError] = useState('')
  const [add, setAdd] = useState('')
  const base = `/api/share/${token}`
  const load = useCallback(() => {
    fetch(base).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); return r.json() }).then(setD).catch((e) => setError(e.message))
  }, [base])
  useEffect(load, [load])

  if (error && !d) return <div className="center"><div className="glass auth"><h1>Fiscally Fit</h1><div>{error}</div></div></div>
  if (!d) return <div className="center muted">Loading…</div>
  const p = d.people
  const act = async (fn: () => Promise<void>) => { try { await fn(); load() } catch (e) { setError((e as Error).message) } }
  const addItem = (e: FormEvent) => { e.preventDefault(); act(async () => { await call(`${base}/list`, { name: add }); setAdd('') }) }
  const dueText = (c: Share['chores'][number]) => c.days_left < 0 ? `${-c.days_left} days overdue` : c.days_left === 0 ? 'due today' : `due in ${c.days_left} days`

  return (
    <>
      <div className="ambient house"><span className="o1" /><span className="o2" /></div>
      <div className="shell" style={{ maxWidth: 820 }}>
        <main className="main">
          <div className="toolbar"><h1>Our place</h1><span className="muted small">Shared with {d.label}</span></div>
          {error && <div className="error">{error}</div>}

          <section className="glass card">
            <h2>{MONTHS[d.month - 1]} bills · {money(d.this_month.total)}</h2>
            <div className="split2">
              {(['a', 'b'] as const).map((k) => (
                <div className="sub-card" key={k}>
                  <b>{p[k]}</b>
                  <div className="line"><span className="muted">Share</span><span>{money(d.this_month.share[k])}</span></div>
                  <div className="line"><span className="muted">Put in</span><span>{money(d.this_month.contributed[k])}</span></div>
                  <div className="line"><b>{d.this_month.owed[k] >= 0 ? 'Still owes' : 'Put in extra'}</b><b>{money(Math.abs(d.this_month.owed[k]))}</b></div>
                </div>
              ))}
            </div>
            {d.this_month.bills.length > 0 && <div className="scroll"><table>
              <thead><tr><th>Bill</th><th className="num">Amount</th><th className="num">{p.a}</th><th className="num">{p.b}</th></tr></thead>
              <tbody>{d.this_month.bills.map((b) => <tr key={b.name}><td>{b.name}</td><td className="num">{money(b.amount)}</td>
                <td className="num">{b.a ? money(b.a) : '—'}</td><td className="num">{b.b ? money(b.b) : '—'}</td></tr>)}</tbody>
            </table></div>}
            <div className="small muted">Last month ({MONTHS[d.last_month.month - 1]}): total {money(d.last_month.total)} · {p.a} owed {money(d.last_month.owed.a)} · {p.b} owed {money(d.last_month.owed.b)}</div>
          </section>

          <section className="glass card">
            <h2>Shopping list ({d.shopping.length})</h2>
            {d.can_edit && <form className="form" onSubmit={addItem}>
              <input value={add} onChange={(e) => setAdd(e.target.value)} placeholder="We need…" aria-label="Add to list" style={{ flex: 1 }} />
              <button className="btn">Add</button></form>}
            <div className="list">
              {d.shopping.length === 0 && <div className="muted small">Nothing needed right now.</div>}
              {d.shopping.map((i) => (
                <div className="item" key={i.id}>
                  {i.photo_url && <img src={i.photo_url} alt="" style={{ width: 40, height: 40, borderRadius: 8, objectFit: 'cover' }} />}
                  <span style={{ flex: 1 }}>{i.name} <span className="muted small">· {i.quantity}{i.unit ? ` ${i.unit}` : ''} left</span></span>
                  {d.can_edit && <button className="btn small" onClick={() => act(() => call(`${base}/items/${i.id}/bought`, { count: 1 }))}>Got it</button>}
                </div>
              ))}
            </div>
          </section>

          <section className="glass card">
            <h2>Upkeep</h2>
            <div className="list">
              {d.chores.length === 0 && <div className="muted small">No reminders set up.</div>}
              {d.chores.map((c) => (
                <div className="item" key={c.id}>
                  <span className={'status-dot ' + c.status} aria-hidden="true" />
                  <span style={{ flex: 1 }}>{c.name} <span className={'small ' + (c.status === 'overdue' ? 'up' : 'muted')}>· {dueText(c)}</span></span>
                  {d.can_edit && <button className="btn plain small" onClick={() => act(() => call(`${base}/chores/${c.id}/done`))}>Done</button>}
                </div>
              ))}
            </div>
          </section>
        </main>
      </div>
    </>
  )
}
