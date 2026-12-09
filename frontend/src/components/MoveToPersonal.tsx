import { useEffect, useState } from 'react'
import { api } from '../api'

interface Options { accounts: { id: number; name: string }[]; default_account: string; categories: { id: number; name: string; kind: string }[] }
interface Result { moved: number; restored: number; skipped: number; account: string; uncategorized: number }

/** The bar shown while picking House transactions to move to your Personal side (the reverse of Move to House). */
export default function MoveToPersonal({ ids, total, onSelectAll, selectingAll, onClear, onDone }: {
  ids: number[]; total: number; onSelectAll: () => void; selectingAll: boolean; onClear: () => void; onDone: (msg: string) => void
}) {
  const [opts, setOpts] = useState<Options | null>(null)
  const [account, setAccount] = useState('')
  const [category, setCategory] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get<Options>('/api/move-to-personal').then((o) => {
      setOpts(o)
      const existing = o.accounts.find((a) => a.name === o.default_account)
      setAccount(existing ? `acct:${existing.id}` : `new:${o.default_account}`)
    }).catch((e) => setError((e as Error).message))
  }, [])

  const run = async () => {
    setBusy(true); setError('')
    try {
      const r = await api.post<Result>('/api/move-to-personal', { ids, account, category_id: category || null })
      onDone(`Moved ${r.moved} transaction${r.moved === 1 ? '' : 's'} to your Personal side` +
        (r.moved > r.restored ? ` (${r.account})` : '') + '.' +
        (r.restored ? ` ${r.restored} had come from Personal and went back to where they were.` : '') +
        (r.uncategorized ? ` ${r.uncategorized} need a category.` : '') +
        (r.skipped ? ` ${r.skipped} were already moved or hidden.` : '') +
        ' They no longer count in House totals or settle-up. Switch to Personal to see them; each has a “Move back” button.')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="glass move-bar" role="region" aria-label="Move to Personal">
      <div className="move-count">
        <b>{ids.length.toLocaleString()} selected</b>
        {ids.length < total && <button className="linklike" onClick={onSelectAll} disabled={selectingAll}>
          {selectingAll ? 'Selecting…' : `Select all ${total.toLocaleString()} shown by these filters`}</button>}
        {ids.length > 0 && <button className="linklike" onClick={onClear}>Clear</button>}
      </div>
      {opts && (
        <div className="form">
          <label className="small">Your Personal account
            <select value={account} onChange={(e) => setAccount(e.target.value)}>
              {!opts.accounts.some((a) => a.name === opts.default_account) && <option value={`new:${opts.default_account}`}>New: {opts.default_account}</option>}
              {opts.accounts.map((a) => <option key={a.id} value={`acct:${a.id}`}>{a.name}</option>)}
            </select></label>
          <label className="small">Personal category
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Match by name / sort automatically</option>
              {opts.categories.filter((c) => c.kind === 'expense').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></label>
          <button className="btn" onClick={run} disabled={busy || ids.length === 0}>
            {busy ? 'Moving…' : `Move ${ids.length || ''} to Personal`}</button>
        </div>
      )}
      {error && <div className="error">{error}</div>}
    </div>
  )
}
