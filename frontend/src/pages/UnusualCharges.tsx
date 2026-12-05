import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

interface Odd { id: string; kind: string; why: string; posted: string; rows: { id: number; payee: string }[] }
const LABEL: Record<string, string> = { double_charge: 'Possible double charge', big_for_payee: 'Bigger than usual',
  price_up: 'Price went up', new_payee_large: 'New payee, large charge' }

/** A short list of charges worth a second look, with "This is fine". */
export default function UnusualCharges({ book }: { book: string }) {
  const [items, setItems] = useState<Odd[] | null>(null)
  const load = () => api.get<{ items: Odd[] }>('/api/anomalies', { book }).then((r) => setItems(r.items)).catch(() => setItems([]))
  useEffect(() => { load() }, [book]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!items || items.length === 0) return null
  const ok = async (o: Odd) => { await api.post('/api/anomalies/dismiss', { id: o.id }).catch(() => {}); load() }
  return (
    <section className="glass card">
      <div className="toolbar" style={{ marginBottom: 2 }}>
        <h2 style={{ margin: 0 }}>Worth a second look</h2>
        <span className="small muted">last 45 days · alerts can be turned on in Settings</span>
      </div>
      <div className="list">
        {items.slice(0, 5).map((o) => (
          <div key={o.id} className="item odd-row">
            <span className={`tag k-${o.kind}`}>{LABEL[o.kind] ?? o.kind}</span>
            <span className="small" style={{ flex: 1 }}>{o.why}</span>
            <Link className="btn plain small" to={`/transactions?q=${encodeURIComponent(o.rows[o.rows.length - 1].payee.slice(0, 30))}`}>See it</Link>
            <button className="btn plain small" onClick={() => ok(o)}>This is fine</button>
          </div>
        ))}
      </div>
      {items.length > 5 && <div className="small muted">and {items.length - 5} more</div>}
    </section>
  )
}
