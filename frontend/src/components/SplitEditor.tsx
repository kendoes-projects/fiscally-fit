import { useEffect, useState } from 'react'
import { api, Category } from '../api'
import { money } from '../format'

interface Part { amount: string; category_id: string; note: string }
interface Got { parts: { id: number; amount: number; category_id: number | null; note: string | null }[]; from_receipt: { amount: number; note: string; category_id: number | null }[]; amount: number; has_parts: boolean }

/** Split one charge into parts with their own categories. The parts count; the original stops counting. */
export default function SplitEditor({ txId, categories, onDone }: { txId: number; categories: Category[]; onDone: () => void }) {
  const [g, setG] = useState<Got | null>(null)
  const [lines, setLines] = useState<Part[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    api.get<Got>(`/api/transactions/${txId}/split`).then((r) => {
      setG(r)
      const total = Math.abs(r.amount)
      setLines(r.parts.length ? r.parts.map((p) => ({ amount: Math.abs(p.amount).toFixed(2), category_id: String(p.category_id ?? ''), note: p.note ?? '' }))
        : [{ amount: total.toFixed(2), category_id: '', note: '' }, { amount: '', category_id: '', note: '' }])
    }).catch((e) => setError(e.message))
  }, [txId])
  if (!g) return <div className="split-box small muted">{error || 'Loading…'}</div>
  const total = Math.abs(g.amount)
  const sum = lines.reduce((n, l) => n + (Number(l.amount) || 0), 0)
  const left = Math.round((total - sum) * 100) / 100
  const set = (i: number, p: Partial<Part>) => setLines(lines.map((l, k) => (k === i ? { ...l, ...p } : l)))
  const save = async () => {
    setError('')
    try { await api.put(`/api/transactions/${txId}/split`, { lines: lines.map((l) => ({ amount: Number(l.amount) || 0, category_id: l.category_id ? Number(l.category_id) : null, note: l.note })) }); onDone() }
    catch (e) { setError((e as Error).message) }
  }
  const undo = async () => { await api.del(`/api/transactions/${txId}/split`).catch(() => {}); onDone() }
  return (
    <div className="split-box">
      <div className="small"><strong>Split {money(total)}</strong> into parts with their own categories. The parts count toward budgets and reports; the original stops counting.</div>
      {lines.map((l, i) => (
        <div key={i} className="form split-line">
          <input type="number" step="0.01" min="0" value={l.amount} aria-label="Amount" style={{ width: 100 }} onChange={(e) => set(i, { amount: e.target.value })} />
          <select value={l.category_id} aria-label="Category" onChange={(e) => set(i, { category_id: e.target.value })}>
            <option value="">Needs a category</option>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <input placeholder="What it was (optional)" value={l.note} onChange={(e) => set(i, { note: e.target.value })} style={{ width: 200 }} />
          {lines.length > 2 && <button className="btn plain small" aria-label="Remove part" onClick={() => setLines(lines.filter((_, k) => k !== i))}>×</button>}
        </div>
      ))}
      <div className="form">
        <button className="btn plain small" onClick={() => setLines([...lines, { amount: left > 0 ? left.toFixed(2) : '', category_id: '', note: '' }])}>+ Part</button>
        {g.from_receipt.length > 0 && <button className="btn plain small" onClick={() => setLines(g.from_receipt.map((r) => ({ amount: r.amount.toFixed(2), category_id: String(r.category_id ?? ''), note: r.note })))}>
          Use the receipt's {g.from_receipt.length} items</button>}
        <span className={`small ${Math.abs(left) < 0.005 ? 'pos' : 'neg'}`}>{Math.abs(left) < 0.005 ? 'Adds up ✓' : left > 0 ? `${money(left)} still to place` : `${money(-left)} too much`}</span>
        <button className="btn small" disabled={Math.abs(left) >= 0.005} onClick={save}>Save split</button>
        {g.has_parts && <button className="btn plain small" onClick={undo}>Undo split</button>}
        <button className="btn plain small" onClick={onDone}>Cancel</button>
      </div>
      {error && <div className="error">{error}</div>}
    </div>
  )
}
