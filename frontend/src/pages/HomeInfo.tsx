import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, VaultEntryT } from '../api'
import { parseIso } from '../format'
import { uploadForm } from '../images'

const KINDS = ['Appliance', 'Warranty', 'Document', 'Vehicle', 'Lease', 'Insurance', 'Other']
const nice = (d: string) => parseIso(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
const size = (n: number) => n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.ceil(n / 1e3)} KB`

export default function HomeInfo() {
  const [entries, setEntries] = useState<VaultEntryT[] | null>(null)
  const [editing, setEditing] = useState<VaultEntryT | null>(null)
  const [adding, setAdding] = useState(false)
  const [kind, setKind] = useState('All')
  const [error, setError] = useState('')
  const load = useCallback(() => { api.get<VaultEntryT[]>('/api/vault').then(setEntries).catch((e) => setError(e.message)) }, [])
  useEffect(load, [load])

  const shown = (entries ?? []).filter((e) => kind === 'All' || e.kind === kind)
  const flagged = (entries ?? []).filter((e) => e.expiring || e.expired)

  return (
    <>
      <div className="toolbar">
        <h1>Home info</h1>
        <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => { setAdding(!adding); setEditing(null) }}>{adding ? 'Close' : '+ Add'}</button>
      </div>
      <div className="small muted">Model numbers, filter sizes, warranties, manuals, your lease and insurance — one place to look. Things with an end date get a reminder.</div>
      {error && <div className="error">{error}</div>}
      {(adding || editing) && <EntryForm entry={editing ?? undefined} onDone={() => { setAdding(false); setEditing(null); load() }} />}
      {flagged.length > 0 && (
        <div className="glass banner warn small">{flagged.map((e) => `${e.name} ${e.expired ? 'ended' : 'ends'} ${nice(e.expires_on!)}`).join(' · ')}</div>
      )}
      <div className="seg" style={{ alignSelf: 'flex-start', flexWrap: 'wrap' }}>
        {['All', ...KINDS].map((k) => <button key={k} className={kind === k ? 'on' : ''} onClick={() => setKind(k)}>{k}</button>)}
      </div>
      {entries && shown.length === 0 && <div className="glass card empty">Nothing here yet. Start with the things you look up most: the HVAC filter size, the fridge's water filter model, your lease end date.</div>}
      <div className="item-grid wide">
        {shown.map((e) => (
          <section key={e.id} className="glass card">
            <div className="toolbar"><span className="tag">{e.kind}</span><button className="btn plain small" onClick={() => { setEditing(e); setAdding(false); window.scrollTo({ top: 0, behavior: 'smooth' }) }}>Edit</button></div>
            <h2>{e.name}</h2>
            <div className="small" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {(e.brand || e.model) && <div><span className="muted">Model:</span> {[e.brand, e.model].filter(Boolean).join(' ')}</div>}
              {e.serial && <div><span className="muted">Serial:</span> {e.serial}</div>}
              {e.purchased_on && <div><span className="muted">Bought:</span> {nice(e.purchased_on)}</div>}
              {e.expires_on && <div className={e.expired ? 'up' : e.expiring ? 'warn-text' : ''}><span className="muted">{e.kind === 'Lease' ? 'Lease ends' : e.kind === 'Insurance' ? 'Renews' : 'Warranty until'}:</span> {nice(e.expires_on)}{e.days_left !== null && e.days_left >= 0 ? ` (${e.days_left} days)` : ''}</div>}
              {e.kind === 'Vehicle' && <div><span className="muted">Odometer:</span> {e.odometer?.toLocaleString() ?? '—'} mi{e.odometer_date ? ` · ${nice(e.odometer_date)}` : ''} · <Link to="/upkeep">mileage upkeep</Link></div>}
              {e.notes && <div style={{ whiteSpace: 'pre-wrap' }}>{e.notes}</div>}
            </div>
            {e.kind === 'Vehicle' && <Odometer e={e} onDone={load} />}
            {e.files.length > 0 && <div className="list small">{e.files.map((f) => (
              <div className="item" key={f.id}><a href={f.url} target="_blank" rel="noreferrer" style={{ flex: 1 }}>{f.filename}</a><span className="muted">{size(f.size)}</span></div>
            ))}</div>}
          </section>
        ))}
      </div>
    </>
  )
}

function Odometer({ e, onDone }: { e: VaultEntryT; onDone: () => void }) {
  const [v, setV] = useState('')
  const save = async (ev: FormEvent) => { ev.preventDefault(); await api.patch(`/api/vault/${e.id}`, { odometer: Number(v) }); setV(''); onDone() }
  return (
    <form className="form" onSubmit={save}>
      <input type="number" min={0} value={v} onChange={(x) => setV(x.target.value)} placeholder="New odometer reading" aria-label="Odometer" style={{ width: 190 }} required />
      <button className="btn plain small">Update</button>
    </form>
  )
}

function EntryForm({ entry, onDone }: { entry?: VaultEntryT; onDone: () => void }) {
  const [f, setF] = useState({
    kind: entry?.kind ?? 'Appliance', name: entry?.name ?? '', brand: entry?.brand ?? '', model: entry?.model ?? '',
    serial: entry?.serial ?? '', purchased_on: entry?.purchased_on ?? '', expires_on: entry?.expires_on ?? '',
    remind_days: String(entry?.remind_days ?? 30), odometer: entry?.odometer ? String(entry.odometer) : '', notes: entry?.notes ?? '',
  })
  const [files, setFiles] = useState<FileList | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    const body = { ...f, remind_days: Number(f.remind_days) || 30, odometer: f.odometer ? Number(f.odometer) : undefined,
      purchased_on: f.purchased_on || (entry ? '' : undefined), expires_on: f.expires_on || (entry ? '' : undefined) }
    try {
      const saved = entry ? await api.patch<VaultEntryT>(`/api/vault/${entry.id}`, body) : await api.post<VaultEntryT>('/api/vault', body)
      for (const file of Array.from(files ?? [])) {
        const fd = new FormData()
        fd.append('file', file, file.name)
        await uploadForm(`/api/vault/${saved.id}/files`, fd)
      }
      onDone()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  const remove = async () => { if (entry && confirm(`Delete ${entry.name} and its files?`)) { await api.del(`/api/vault/${entry.id}`); onDone() } }
  const removeFile = async (id: number) => { await api.del(`/api/vault/files/${id}`); onDone() }
  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value })
  return (
    <form className="glass card" onSubmit={submit}>
      <h2>{entry ? `Edit ${entry.name}` : 'Add to home info'}</h2>
      <div className="form">
        <label className="field">Type<select value={f.kind} onChange={set('kind')}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
        <label className="field">Name<input value={f.name} onChange={set('name')} required placeholder={f.kind === 'Vehicle' ? 'Car' : 'Fridge'} /></label>
        <label className="field">Brand<input value={f.brand} onChange={set('brand')} /></label>
        <label className="field">Model<input value={f.model} onChange={set('model')} /></label>
        <label className="field">Serial<input value={f.serial} onChange={set('serial')} /></label>
      </div>
      <div className="form">
        <label className="field">Bought on<input type="date" value={f.purchased_on} onChange={set('purchased_on')} /></label>
        <label className="field">{f.kind === 'Lease' ? 'Lease ends' : f.kind === 'Insurance' ? 'Renews on' : 'Warranty / ends on'}<input type="date" value={f.expires_on} onChange={set('expires_on')} /></label>
        <label className="field">Remind me (days before)<input type="number" min={1} value={f.remind_days} onChange={set('remind_days')} style={{ width: 120 }} /></label>
        {f.kind === 'Vehicle' && <label className="field">Odometer (miles)<input type="number" min={0} value={f.odometer} onChange={set('odometer')} style={{ width: 140 }} /></label>}
      </div>
      <label className="field">Notes (filter size, where you bought it, policy number…)<textarea rows={3} value={f.notes} onChange={set('notes')} /></label>
      <label className="field">Attach manuals, photos or documents<input type="file" multiple onChange={(e) => setFiles(e.target.files)} /></label>
      {entry && entry.files.length > 0 && <div className="small">{entry.files.map((x) => <div key={x.id}>{x.filename} <button type="button" className="btn danger small" onClick={() => removeFile(x.id)}>Remove</button></div>)}</div>}
      <div className="form">
        <button className="btn" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button type="button" className="btn plain" onClick={onDone}>Cancel</button>
        {entry && <button type="button" className="btn danger" onClick={remove}>Delete</button>}
      </div>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
