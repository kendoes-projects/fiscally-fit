import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'

/** "Start over": erase what CSV imports brought in, so a file can be imported fresh. Counts first, then confirm. */

interface Acct { account_id: number; account: string; count: number; first: string; last: string }
interface Preview { transactions: number; parts: number; accounts_removed: number }

const nice = (iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

export default function EraseImports({ onErased }: { onErased: () => void }) {
  const { book } = useApp()
  const [open, setOpen] = useState(false)
  const [accts, setAccts] = useState<Acct[] | null>(null)
  const [pick, setPick] = useState<number | ''>('')
  const [range, setRange] = useState({ start: '', end: '' })
  const [preview, setPreview] = useState<Preview | null>(null)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => api.get<{ accounts: Acct[] }>(`/api/csv/history?book=${book}`).then((r) => setAccts(r.accounts)).catch((e) => setError(e.message))
  useEffect(() => { if (open) load() }, [open, book]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setPreview(null), [pick, range.start, range.end])

  const body = (confirm: boolean) => ({ book, account_id: pick || null, start: range.start || null, end: range.end || null, confirm })
  const count = async () => {
    setError(''); setMsg(''); setBusy(true)
    try { setPreview(await api.post<Preview>('/api/csv/erase', body(false))) } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }
  const erase = async () => {
    setError(''); setBusy(true)
    try {
      const r = await api.post<Preview>('/api/csv/erase', body(true))
      setMsg(`Erased ${r.transactions} imported transaction${r.transactions === 1 ? '' : 's'}${r.accounts_removed ? ` and ${r.accounts_removed} empty account${r.accounts_removed === 1 ? '' : 's'} the import had made` : ''}. You can import your file again now.`)
      setPreview(null); load(); onErased()
    } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }
  const total = accts?.reduce((n, a) => n + a.count, 0) ?? 0

  return (
    <div className="erase-box">
      <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Start over: erase earlier CSV imports…'}</button>
      {open && <div className="erase-body">
        <div className="small muted">Removes transactions that came from CSV imports, so you can import a corrected file from scratch.
          Bank-synced and hand-added transactions aren't touched. Categories, notes and splits you set on imported rows go with them.
          This can't be undone, so back up first if you're not sure.</div>
        {accts && accts.length === 0 && <div className="small">There's nothing from CSV imports to erase.</div>}
        {accts && accts.length > 0 && <>
          <table className="table small">
            <thead><tr><th>Account</th><th className="num">Imported rows</th><th>Dates</th></tr></thead>
            <tbody>{accts.map((a) => <tr key={a.account_id}><td>{a.account}</td><td className="num">{a.count}</td><td>{nice(a.first)} to {nice(a.last)}</td></tr>)}</tbody>
          </table>
          <div className="form">
            <label className="small">Which<select value={pick} onChange={(e) => setPick(e.target.value ? Number(e.target.value) : '')}>
              <option value="">All accounts ({total})</option>
              {accts.map((a) => <option key={a.account_id} value={a.account_id}>{a.account} ({a.count})</option>)}</select></label>
            <label className="small">From (optional)<input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} /></label>
            <label className="small">To (optional)<input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} /></label>
            {!preview && <button className="btn plain" onClick={count} disabled={busy}>Count what would go</button>}
          </div>
          {preview && (preview.transactions === 0
            ? <div className="small">Nothing imported matches that. Try another account or dates.</div>
            : <div className="erase-confirm">
                <span>This erases <b>{preview.transactions}</b> imported transaction{preview.transactions === 1 ? '' : 's'}{preview.parts ? ` (plus ${preview.parts} split part${preview.parts === 1 ? '' : 's'})` : ''}.</span>
                <span className="form" style={{ gap: 8 }}>
                  <button className="btn danger" onClick={erase} disabled={busy}>Yes, erase {preview.transactions}</button>
                  <button className="btn plain" onClick={() => setPreview(null)}>Cancel</button></span>
              </div>)}
        </>}
        {msg && <div className="small pos">{msg}</div>}
        {error && <div className="error small">{error}</div>}
      </div>}
    </div>
  )
}
