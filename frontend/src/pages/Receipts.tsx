import PhoneMenu from '../components/PhoneMenu'
import { ChangeEvent, useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ReceiptT, Tx } from '../api'
import { useApp } from '../App'
import { money, shortDate } from '../format'
import { uploadReceipt } from '../images'

interface Data { receipts: ReceiptT[]; requests: Tx[]; vision_model: string; hour: number }
type Action = 'add' | 'new' | 'skip'
interface DraftLine {
  index: number; name: string; quantity: number; price: number | null; units: number; supply: boolean | null
  action: Action; item_id: number | null; item_name: string | null; item_quantity: number | null
  new_name: string; new_category: string
}
interface Draft { house: boolean; categories: string[]; lines: DraftLine[]; supplies: { id: number; name: string; quantity: number; unit: string | null }[] }
interface Edit { action: Action; item_id: number | null; add: string; name: string; category: string }
const num = (n: number) => (Number.isInteger(n) ? String(n) : String(Math.round(n * 100) / 100))

const STATUS: Record<string, string> = { waiting: 'Waiting to be read', done: 'Read — check it', failed: "Couldn't read", reviewed: 'Done' }

export default function Receipts() {
  const { ai, reloadReceipts } = useApp()
  const [params] = useSearchParams()
  const focusTx = Number(params.get('tx')) || null
  const [data, setData] = useState<Data | null>(null)
  const [busy, setBusy] = useState<string>('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get<Data>('/api/receipts').then(setData).catch((e) => setError(e.message))
    reloadReceipts()
  }, [reloadReceipts])
  useEffect(load, [load])

  const [progress, setProgress] = useState('')
  const upload = async (e: ChangeEvent<HTMLInputElement>, txId?: number) => {
    const files = Array.from(e.target.files || [])
    e.target.value = ''
    if (!files.length) return
    setBusy('upload'); setError(''); setMsg('')
    let saved = 0
    const failed: string[] = []
    for (const [i, f] of files.entries()) {
      setProgress(files.length > 1 ? `Saving ${i + 1} of ${files.length}…` : 'Saving…')
      try {
        await uploadReceipt(f, files.length === 1 ? txId : undefined)
        saved += 1
      } catch (err) { failed.push(`${f.name || `photo ${i + 1}`}: ${(err as Error).message}`) }
    }
    setProgress(''); setBusy('')
    if (saved) setMsg(`Saved ${saved} receipt${saved === 1 ? '' : 's'}. ${saved === 1 ? 'It' : 'They'} will be read at ${hourText(data?.hour ?? 3)}, or choose "Read now".`
      + (files.length > 1 ? ' Each one is matched to its purchase by amount and date once it\'s read.' : ''))
    if (failed.length) setError(`Couldn't save ${failed.length}: ${failed.slice(0, 3).join('; ')}${failed.length > 3 ? '…' : ''}`)
    load()
  }
  const skip = async (t: Tx) => { await api.post(`/api/receipts/requests/${t.id}/skip`); load() }
  const readNow = async () => {
    setBusy('read'); setError(''); setMsg('')
    try {
      const r = await api.post<{ done: number; failed: number }>('/api/receipts/process')
      setMsg(`Read ${r.done} receipt${r.done === 1 ? '' : 's'}${r.failed ? `, ${r.failed} couldn't be read` : ''}.`)
      load()
    } catch (err) { setError((err as Error).message) } finally { setBusy('') }
  }

  const recheck = async (reread: boolean) => {
    setBusy(reread ? 'reread' : 'recheck'); setError(''); setMsg('')
    try {
      const r = await api.post<{ checked: number; linked: number; moved: number; queued: number; still_unmatched: number; reading?: boolean }>(
        '/api/receipts/recheck', { days: 35, reread })
      const found = r.linked + r.moved
      setMsg([`Looked at ${r.checked} receipt${r.checked === 1 ? '' : 's'} from the last 5 weeks.`,
        found ? `Linked ${found} to charges that have posted since.` : 'No new matches.',
        r.queued ? (r.reading ? `Reading ${r.queued} again now — refresh in a few minutes.` : `${r.queued} will be read again tonight.`) : '',
        !reread && r.still_unmatched ? `${r.still_unmatched} still have no charge; "Read again with AI" re-reads them.` : ''].filter(Boolean).join(' '))
      load()
    } catch (err) { setError((err as Error).message) } finally { setBusy('') }
  }

  if (!data) return <div className="muted">{error || 'Loading…'}</div>
  const waiting = data.receipts.filter((r) => r.status === 'waiting').length
  const ordered = focusTx ? [...data.requests].sort((a, b) => (a.id === focusTx ? -1 : b.id === focusTx ? 1 : 0)) : data.requests

  return (
    <>
      <div className="toolbar">
        <h1>Receipts</h1>
        <div className="form">
          <label className="btn" style={{ display: 'grid', placeItems: 'center' }} title="Pick one or many from your photo library or files">
            {busy === 'upload' ? (progress || 'Saving…') : '+ Upload receipts'}
            <input type="file" accept="image/*" multiple onChange={(e) => upload(e)} disabled={busy === 'upload'} style={{ display: 'none' }} /></label>
          <label className="btn plain" style={{ display: 'grid', placeItems: 'center' }}>Take photo
            <input type="file" accept="image/*" capture="environment" onChange={(e) => upload(e)} disabled={busy === 'upload'} style={{ display: 'none' }} /></label>
          {waiting > 0 && (data.vision_model || ai?.cloud?.routes?.receipts === 'cloud') && <button className="btn plain" onClick={readNow} disabled={busy === 'read'}>{busy === 'read' ? 'Reading…' : `Read now (${waiting})`}</button>}
        </div>
      </div>
      <div className="small muted">
        Photos are saved right away and read overnight at {hourText(data.hour)} by {data.vision_model || 'a vision model'} on your server, when nothing else needs the GPU.
        The model is unloaded afterwards. Change the time in <Link to="/settings">Settings</Link>.
        Upload several at once from your photo library: each one is matched to its purchase by amount and date after it's read.
      </div>
      {!data.vision_model && ai?.cloud?.routes?.receipts !== 'cloud' && <div className="glass banner warn small"><span>Pick a vision model (e.g. qwen2.5vl:3b or llava) in <Link to="/settings">Settings → Local AI</Link> so receipts can be read. You can upload them now; they'll wait.</span></div>}
      {!ai?.enabled && data.vision_model && ai?.cloud?.routes?.receipts !== 'cloud' && <div className="glass banner warn small"><span>Local AI is turned off in <Link to="/settings">Settings</Link>, so receipts won't be read until it's on.</span></div>}
      <div className="form">
        <PhoneMenu label="Recheck receipts">
        <button className="btn plain small" onClick={() => recheck(false)} disabled={!!busy}
          title="Receipts scanned before their charge posted get linked now. This also runs after every bank sync.">
          {busy === 'recheck' ? 'Checking…' : 'Recheck last month'}</button>
        <button className="btn plain small" onClick={() => recheck(true)} disabled={!!busy}
          title="Also re-read, with the AI, receipts from the last 5 weeks that failed or still have no charge">
          {busy === 'reread' ? 'Queuing…' : 'Read again with AI'}</button>
        </PhoneMenu>
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}

      <section className="glass card" style={{ padding: '6px 0' }}>
        <div className="tx"><h2 style={{ flex: 1 }}>Waiting for a receipt ({data.requests.length})</h2></div>
        {data.requests.length === 0 && <div className="empty"><img className="art" src="/art/card.webp" alt="" width={220} height={137} />You're all caught up.</div>}
        {ordered.map((t) => (
          <div className={'tx' + (t.id === focusTx ? ' focus' : '')} key={t.id}>
            <div className="date">{shortDate(t.posted)}</div>
            <div className="who"><div className="name">{t.payee}</div><div className="raw">{t.category} · {t.account}</div></div>
            <div className="ctl">
              <label className="btn small" style={{ display: 'grid', placeItems: 'center' }}>Add receipt
                <input type="file" accept="image/*" onChange={(e) => upload(e, t.id)} style={{ display: 'none' }} /></label>
              <button className="btn plain small" onClick={() => skip(t)}>No receipt</button>
            </div>
            <div className="amt">{money(t.amount)}</div>
          </div>
        ))}
      </section>

      {data.receipts.map((r) => <ReceiptCard key={r.id} r={r} onChange={load} />)}
    </>
  )
}

function hourText(h: number) {
  return new Date(2000, 0, 1, h).toLocaleTimeString('en-US', { hour: 'numeric' })
}

function ReceiptCard({ r, onChange }: { r: ReceiptT; onChange: () => void }) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [edits, setEdits] = useState<Record<number, Edit>>({})
  const [saving, setSaving] = useState(false)
  const [open, setOpen] = useState(r.status === 'done')
  const [msg, setMsg] = useState('')

  useEffect(() => {
    if (open && r.status === 'done' && r.items.length) {
      api.get<Draft>(`/api/receipts/${r.id}/supplies`).then((d) => {
        setDraft(d)
        setEdits(Object.fromEntries(d.lines.map((l) => [l.index, {
          action: l.action, item_id: l.item_id, add: num(l.units), name: l.new_name, category: l.new_category,
        }])))
      })
    }
  }, [open, r.id, r.status, r.items.length])

  const set = (i: number, patch: Partial<Edit>) => setEdits((e) => ({ ...e, [i]: { ...e[i], ...patch } }))
  const chosen = Object.entries(edits).filter(([, e]) => e.action === 'add' ? !!e.item_id : e.action === 'new' ? !!e.name.trim() : false)
  const apply = async () => {
    setSaving(true)
    const picks = chosen.map(([, e]) => e.action === 'add'
      ? { action: 'add', item_id: e.item_id, add: Number(e.add) || 1 }
      : { action: 'new', name: e.name.trim(), category: e.category, add: Number(e.add) || 1 })
    try {
      const res = await api.post<{ updated: number; created: number }>(`/api/receipts/${r.id}/supplies`, { picks })
      setMsg([res.updated ? `updated ${res.updated}` : '', res.created ? `added ${res.created} new` : ''].filter(Boolean).join(', ') || 'Saved')
      onChange()
    } finally { setSaving(false) }
  }
  const remove = async () => { if (confirm('Delete this receipt?')) { await api.del(`/api/receipts/${r.id}`); onChange() } }
  const retry = async () => { await api.post(`/api/receipts/${r.id}/retry`); onChange() }

  return (
    <section className="glass card">
      <div className="toolbar">
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <a href={r.image_url} target="_blank" rel="noreferrer" className="item-photo"><img src={r.image_url} alt="Receipt" /></a>
          <div>
            <div style={{ fontWeight: 600 }}>{r.merchant ?? (r.note || 'Receipt')} {r.total !== null && <>· {money(r.total)}</>}</div>
            <div className="small muted">{STATUS[r.status]}{r.date ? ` · ${shortDate(r.date)}` : ''}{r.uploaded_at ? ` · added ${new Date(r.uploaded_at).toLocaleDateString()}` : ''}</div>
            {r.transaction ? <div className="small good">Matched to {r.transaction.payee} {money(r.transaction.amount)} on {shortDate(r.transaction.posted)}</div>
              : r.status === 'done' ? <div className="small up">No matching bank charge found yet</div> : null}
            {r.error && <div className="small error">{r.error}</div>}
          </div>
        </div>
        <div className="form">
          {r.status === 'failed' && <button className="btn plain small" onClick={retry}>Try again tonight</button>}
          {r.items.length > 0 && <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Hide items' : `Items (${r.items.length})`}</button>}
          <button className="btn danger small" onClick={remove}>Delete</button>
        </div>
      </div>
      {open && r.items.length > 0 && r.status === 'done' && draft && (
        <div className="draft">
          <div className="draft-head">
            <b>Supplies update</b>
            <span className="small muted">{draft.house
              ? `Filled in from the receipt: ${chosen.length} change${chosen.length === 1 ? '' : 's'} ready. Adjust anything, then save.`
              : 'Supplies are on the House side, so nothing here can be added for you.'}</span>
          </div>
          {draft.lines.map((l) => {
            const e = edits[l.index]
            if (!e) return null
            const target = draft.supplies.find((x) => x.id === e.item_id)
            const after = target ? target.quantity + (Number(e.add) || 0) : null
            return (
              <div key={l.index} className={`draft-line ${e.action}`}>
                <div className="draft-item">
                  <span>{l.name}</span>
                  <span className="small muted">{l.quantity > 1 ? `${l.quantity} × ` : ''}{l.price != null ? money(l.price) : ''}{l.supply === false ? ' · not a household supply' : ''}</span>
                </div>
                {draft.house && (
                  <div className="draft-ctl">
                    <select aria-label={`What to do with ${l.name}`} value={e.action === 'add' ? `i${e.item_id ?? ''}` : e.action}
                      onChange={(ev) => {
                        const v = ev.target.value
                        if (v === 'new' || v === 'skip') set(l.index, { action: v as Action })
                        else set(l.index, { action: 'add', item_id: Number(v.slice(1)) || null })
                      }}>
                      <option value="skip">Don't add</option>
                      <option value="new">New item…</option>
                      <optgroup label="Add to">
                        {draft.supplies.map((x) => <option key={x.id} value={`i${x.id}`}>{x.name}</option>)}
                      </optgroup>
                    </select>
                    {e.action !== 'skip' && <>
                      {e.action === 'new' && <>
                        <input aria-label="New item name" value={e.name} onChange={(ev) => set(l.index, { name: ev.target.value })} style={{ width: 150 }} />
                        <select aria-label="Category" value={e.category} onChange={(ev) => set(l.index, { category: ev.target.value })}>
                          {draft.categories.map((c) => <option key={c}>{c}</option>)}
                        </select>
                      </>}
                      <label className="draft-qty">+<input type="number" min={0.5} step="any" aria-label="How many to add" value={e.add}
                        onChange={(ev) => set(l.index, { add: ev.target.value })} /></label>
                      {target && after !== null && <span className="small muted">{num(target.quantity)} → <b className="good">{num(after)}</b></span>}
                      {e.action === 'new' && <span className="tag">new</span>}
                    </>}
                  </div>
                )}
              </div>
            )
          })}
          <div className="form">
            <button className="btn" onClick={apply} disabled={saving || !draft.house || chosen.length === 0}>
              {saving ? 'Saving…' : `Save ${chosen.length || ''} to Supplies`.replace('  ', ' ')}</button>
            <button className="btn plain" onClick={async () => { await api.post(`/api/receipts/${r.id}/supplies`, { picks: [] }); onChange() }}>Done, nothing to add</button>
          </div>
          {msg && <div className="good small">{msg}</div>}
        </div>
      )}
      {open && r.items.length > 0 && r.status !== 'done' && (
        <div className="scroll"><table>
          <thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Price</th></tr></thead>
          <tbody>{r.items.map((it, i) => <tr key={i}><td>{it.name}</td><td className="num">{it.quantity}</td><td className="num">{it.price != null ? money(it.price) : ''}</td></tr>)}</tbody>
        </table></div>
      )}
    </section>
  )
}
