import { FormEvent, useEffect, useState } from 'react'
import { api, Tx } from '../api'
import { money, money0, shortDate } from '../format'

interface Asset { id: number; name: string; kind: string; purchased_on: string | null; price: number; transaction_id: number | null; life_years: number; resale_pct: number
  value_now: number; value_typed: boolean; straight_line: number; upkeep: number; cost_so_far: number; per_month: number; years_owned: number; life_left: number
  warranty_until: string | null; warranty_days: number | null; sold_on: string | null; sold_for: number | null; notes: string | null
  costs: { id: number; posted: string; payee: string; amount: number }[] }
interface Sug { id: number; posted: string; payee: string; amount: number; category: string | null }
interface Data { assets: Asset[]; kinds: string[]; suggestions: Sug[] }

export default function Assets() {
  const [d, setD] = useState<Data | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [adding, setAdding] = useState<Partial<Asset> | null>(null)
  const [error, setError] = useState('')
  const load = () => api.get<Data>('/api/assets').then(setD).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  const add = async (body: Record<string, unknown>) => {
    try { const a = await api.post<Asset>('/api/assets', body); setAdding(null); await load(); setOpen(a.id) } catch (e) { setError((e as Error).message) }
  }
  if (!d) return <><h1>Assets</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const live = d.assets.filter((a) => !a.sold_on)
  return (
    <>
      <div className="toolbar"><h1>Assets</h1><button className="btn" onClick={() => setAdding({ kind: 'Electronics' })}>+ Add an asset</button></div>
      <p className="muted small" style={{ marginTop: -6 }}>Things you own: what they cost, what they cost to keep, what they're worth now, and the real cost per month of owning them.</p>
      {error && <div className="error">{error}</div>}
      {live.length > 0 && (
        <div className="tiles">
          <div className="glass tile"><span className="label">Worth now</span><span className="value">{money0(live.reduce((n, a) => n + a.value_now, 0))}</span><span className="sub">{live.length} asset{live.length === 1 ? '' : 's'}</span></div>
          <div className="glass tile"><span className="label">Paid</span><span className="value">{money0(live.reduce((n, a) => n + a.price, 0))}</span><span className="sub">+ {money0(live.reduce((n, a) => n + a.upkeep, 0))} upkeep</span></div>
          <div className="glass tile"><span className="label">Owning them costs</span><span className="value">{money0(live.reduce((n, a) => n + a.per_month, 0))}<span className="small muted">/mo</span></span><span className="sub">lost value + upkeep, so far</span></div>
        </div>
      )}
      {adding && <AssetForm a={adding} kinds={d.kinds} onSave={add} onCancel={() => setAdding(null)} />}
      <section className="glass card">
        {d.assets.length === 0 && !adding && <div className="empty">Nothing yet. Add a laptop, the car, a couch{d.suggestions.length ? ' — or pick one of the big purchases below' : ''}.</div>}
        <div className="list">
          {d.assets.map((a) => (
            <div key={a.id} className="item" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', cursor: 'pointer' }} onClick={() => setOpen(open === a.id ? null : a.id)}>
                <span style={{ flex: '1 1 200px' }}><strong>{a.name}</strong> <span className="small muted">· {a.kind}{a.purchased_on ? ` · ${shortDate(a.purchased_on)}` : ''}{a.sold_on ? ' · sold' : ''}</span></span>
                {a.warranty_days !== null && !a.sold_on && <span className={`tag ${a.warranty_days < 0 ? '' : a.warranty_days <= 60 ? 'tag-warn' : ''}`}>{a.warranty_days < 0 ? 'warranty ended' : `warranty ${a.warranty_days}d left`}</span>}
                <span className="num small" style={{ minWidth: 120, textAlign: 'right' }}>paid {money0(a.price)}</span>
                <span className="num" style={{ minWidth: 120, textAlign: 'right' }}><strong>{money0(a.value_now)}</strong><span className="small muted"> now</span></span>
                <span className="num small" style={{ minWidth: 110, textAlign: 'right' }}>{money0(a.per_month)}/mo</span>
              </div>
              {open === a.id && <AssetDetail a={a} kinds={d.kinds} reload={load} />}
            </div>
          ))}
        </div>
      </section>
      {d.suggestions.length > 0 && (
        <section className="glass card">
          <h2>Big purchases you could track</h2>
          <div className="list small">{d.suggestions.map((s) => (
            <div key={s.id} className="item" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <span className="muted" style={{ minWidth: 70 }}>{shortDate(s.posted)}</span><span style={{ flex: 1 }}>{s.payee}{s.category ? <span className="muted"> · {s.category}</span> : null}</span>
              <span className="num">{money(s.amount)}</span>
              <button className="btn plain small" onClick={() => setAdding({ name: s.payee, transaction_id: s.id, price: s.amount, purchased_on: s.posted, kind: 'Electronics' })}>Track it</button>
            </div>))}</div>
        </section>
      )}
    </>
  )
}

function AssetForm({ a, kinds, onSave, onCancel }: { a: Partial<Asset>; kinds: string[]; onSave: (b: Record<string, unknown>) => void; onCancel: () => void }) {
  const [f, setF] = useState({ name: a.name ?? '', kind: a.kind ?? 'Electronics', purchased_on: a.purchased_on ?? '', price: a.price?.toString() ?? '',
    life_years: a.life_years?.toString() ?? '', resale_pct: a.resale_pct?.toString() ?? '', warranty_until: a.warranty_until ?? '',
    value_now: a.value_typed ? a.value_now?.toString() ?? '' : '', sold_on: a.sold_on ?? '', sold_for: a.sold_for?.toString() ?? '', notes: a.notes ?? '' })
  const submit = (e: FormEvent) => { e.preventDefault(); onSave({ ...f, transaction_id: a.transaction_id ?? undefined }) }
  const inp = (k: keyof typeof f, label: string, type = 'text', w = 130, ph = '') => (
    <label className="field">{label}<input type={type} step="any" style={{ width: w }} placeholder={ph} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>)
  return (
    <form className="glass card form-row" onSubmit={submit}>
      {inp('name', 'Name', 'text', 200)}
      <label className="field">Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{kinds.map((k) => <option key={k}>{k}</option>)}</select></label>
      {inp('purchased_on', 'Bought', 'date')}{inp('price', 'Price', 'number', 110)}
      {inp('life_years', 'Lasts (years)', 'number', 90, 'typical')}{inp('resale_pct', 'Worth at end %', 'number', 90, 'typical')}
      {inp('warranty_until', 'Warranty until', 'date')}{inp('value_now', 'Worth now (your guess)', 'number', 120, 'auto')}
      {a.id && <>{inp('sold_on', 'Sold on', 'date')}{inp('sold_for', 'Sold for', 'number', 110)}</>}
      {inp('notes', 'Notes', 'text', 220)}
      <button className="btn">Save</button><button type="button" className="btn plain" onClick={onCancel}>Cancel</button>
    </form>
  )
}

function AssetDetail({ a, kinds, reload }: { a: Asset; kinds: string[]; reload: () => void }) {
  const [editing, setEditing] = useState(false)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Tx[]>([])
  const save = async (b: Record<string, unknown>) => { await api.put(`/api/assets/${a.id}`, b); setEditing(false); reload() }
  const search = async () => { if (!q.trim()) return; const r = await api.get<{ items: Tx[] }>('/api/transactions', { book: 'personal', q, limit: 20 }); setHits(r.items.filter((t) => t.amount < 0)) }
  const link = async (ids: number[], on = true) => { await api.post(`/api/assets/${a.id}/costs`, { ids, on }); setHits([]); reload() }
  const remove = async () => { if (confirm(`Stop tracking ${a.name}?`)) { await api.del(`/api/assets/${a.id}`); reload() } }
  if (editing) return <AssetForm a={a} kinds={kinds} onSave={save} onCancel={() => setEditing(false)} />
  return (
    <div className="small" style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 8 }}>
      <div>Owned {a.years_owned} years{a.sold_on ? '' : ` · about ${a.life_left} years of life left`} · lasts {a.life_years} years, worth {a.resale_pct}% at the end
        {a.value_typed ? ` · straight-line value would be ${money0(a.straight_line)}` : ''}</div>
      <div>Real cost so far: {money0(a.price)} paid + {money0(a.upkeep)} upkeep − {money0(a.value_now)} {a.sold_on ? 'sold for' : 'still worth'} = <strong>{money0(a.cost_so_far)}</strong> ({money0(a.per_month)}/month)</div>
      {a.notes && <div className="muted">{a.notes}</div>}
      {a.costs.length > 0 && <div className="list">{a.costs.map((c) => (
        <div key={c.id} className="item" style={{ display: 'flex', gap: 8 }}><span className="muted" style={{ minWidth: 70 }}>{shortDate(c.posted)}</span><span style={{ flex: 1 }}>{c.payee}</span>
          <span className="num">{money(c.amount)}</span><button className="btn plain small" onClick={() => link([c.id], false)}>Unlink</button></div>))}</div>}
      <div className="form">
        <input placeholder="Find a repair or part to link (e.g. Best Buy)" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') search() }} style={{ width: 280 }} />
        <button className="btn plain small" onClick={search}>Search</button>
        <button className="btn plain small" onClick={() => setEditing(true)}>Edit</button>
        <button className="btn plain small" onClick={remove}>Stop tracking</button>
      </div>
      {hits.length > 0 && <div className="list">{hits.map((t) => (
        <div key={t.id} className="item" style={{ display: 'flex', gap: 8 }}><span className="muted" style={{ minWidth: 70 }}>{shortDate(t.posted)}</span><span style={{ flex: 1 }}>{t.payee}</span>
          <span className="num">{money(-t.amount)}</span><button className="btn small" onClick={() => link([t.id])}>Link as upkeep</button></div>))}</div>}
    </div>
  )
}
