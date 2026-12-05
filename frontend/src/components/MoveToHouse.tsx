import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'

interface Options { accounts: { id: number; name: string }[]; default_account: string; categories: { id: number; name: string; kind: string }[] }
export interface MoveResult { moved: number; skipped: number; account: string; account_ref: string; sorted: number; uncategorized: number; places: { name: string; count: number }[] }

/** The bar shown while picking Personal transactions to move to the House side. */
export default function MoveToHouse({ ids, total, onSelectAll, selectingAll, onClear, onDone }: {
  ids: number[]; total: number; onSelectAll: () => void; selectingAll: boolean; onClear: () => void; onDone: (msg: string, r?: MoveResult, split?: string) => void
}) {
  const { people } = useApp()
  const [opts, setOpts] = useState<Options | null>(null)
  const [account, setAccount] = useState('')
  const [split, setSplit] = useState('shared')
  const [category, setCategory] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get<Options>('/api/move-to-house').then((o) => {
      setOpts(o)
      const existing = o.accounts.find((a) => a.name === o.default_account)
      setAccount(existing ? `acct:${existing.id}` : `new:${o.default_account}`)
    }).catch((e) => setError((e as Error).message))
  }, [])

  const run = async () => {
    setBusy(true); setError('')
    try {
      const r = await api.post<MoveResult>('/api/move-to-house', { ids, account, split, category_id: category || null })
      onDone(`Moved ${r.moved} transaction${r.moved === 1 ? '' : 's'} to House (${r.account}).` +
        (r.uncategorized ? ` ${r.uncategorized} need a House category.` : '') +
        (r.skipped ? ` ${r.skipped} were already moved or hidden.` : '') + ' Switch to House to see them; each has a “Move back” button.', r, split)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="glass move-bar" role="region" aria-label="Move to House">
      <div className="move-count">
        <b>{ids.length.toLocaleString()} selected</b>
        {ids.length < total && <button className="linklike" onClick={onSelectAll} disabled={selectingAll}>
          {selectingAll ? 'Selecting…' : `Select all ${total.toLocaleString()} shown by these filters`}</button>}
        {ids.length > 0 && <button className="linklike" onClick={onClear}>Clear</button>}
      </div>
      {opts && (
        <div className="form">
          <label className="small">House account
            <select value={account} onChange={(e) => setAccount(e.target.value)}>
              {!opts.accounts.some((a) => a.name === opts.default_account) && <option value={`new:${opts.default_account}`}>New: {opts.default_account}</option>}
              {opts.accounts.map((a) => <option key={a.id} value={`acct:${a.id}`}>{a.name}</option>)}
            </select></label>
          <label className="small">Split
            <select value={split} onChange={(e) => setSplit(e.target.value)}>
              <option value="shared">50/50</option>
              <option value="a">{people.a} only</option>
              <option value="b">{people.b} only</option>
            </select></label>
          <label className="small">House category
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Match by name / sort automatically</option>
              {opts.categories.filter((c) => c.kind === 'expense').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></label>
          <button className="btn" onClick={run} disabled={busy || ids.length === 0}>
            {busy ? 'Moving…' : `Move ${ids.length || ''} to House`}</button>
        </div>
      )}
      {error && <div className="error">{error}</div>}
    </div>
  )
}
