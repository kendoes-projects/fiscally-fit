import { FormEvent, useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { iso, parseIso } from '../format'

export interface Chore {
  id: number; name: string; notes: string | null; every_n: number; every_unit: string; last_done: string | null
  next_due: string; days_left: number; status: 'overdue' | 'soon' | 'ok'; item_id: number | null; item: string | null
  vehicle_id: number | null; vehicle: string | null; every_miles: number | null; last_miles: number | null; miles_left: number | null; odometer: number | null
}
interface Vehicle { id: number; name: string; odometer: number | null; kind: string }
interface ItemLite { id: number; name: string; quantity: number }

const SUGGESTED = [
  { name: 'Change HVAC air filter', every_n: 3, every_unit: 'months' },
  { name: 'Check fridge water filter', every_n: 6, every_unit: 'months' },
  { name: 'Change air purifier filter', every_n: 6, every_unit: 'months' },
  { name: 'Full cat litter change', every_n: 2, every_unit: 'weeks' },
  { name: 'Clean dryer vent', every_n: 12, every_unit: 'months' },
  { name: 'Test smoke & CO detectors', every_n: 1, every_unit: 'months' },
  { name: 'Clean range hood filter', every_n: 3, every_unit: 'months' },
]

const nice = (d: string) => parseIso(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
const every = (c: { every_n: number; every_unit: string }) => `Every ${c.every_n === 1 ? '' : c.every_n + ' '}${c.every_n === 1 ? c.every_unit.replace(/s$/, '') : c.every_unit}`

function dueText(c: Chore) {
  if (c.days_left < 0) return `${-c.days_left} day${c.days_left === -1 ? '' : 's'} overdue`
  if (c.days_left === 0) return 'Due today'
  if (c.days_left === 1) return 'Due tomorrow'
  return `Due in ${c.days_left} days · ${nice(c.next_due)}`
}

export default function Upkeep() {
  const { reloadHome } = useApp()
  const [chores, setChores] = useState<Chore[] | null>(null)
  const [items, setItems] = useState<ItemLite[]>([])
  const [vehicles, setVehicles] = useState<Vehicle[]>([])
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<number | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get<Chore[]>('/api/chores').then(setChores).catch((e) => setError(e.message))
    api.get<ItemLite[]>('/api/items').then(setItems).catch(() => {})
    api.get<Vehicle[]>('/api/vault').then((v) => setVehicles(v.filter((x) => x.kind === 'Vehicle'))).catch(() => {})
    reloadHome()
  }, [reloadHome])
  useEffect(load, [load])

  const done = async (c: Chore) => { await api.post(`/api/chores/${c.id}/done`, {}); load() }
  const remove = async (c: Chore) => {
    if (!confirm(`Delete "${c.name}"?`)) return
    await api.del(`/api/chores/${c.id}`)
    load()
  }
  const addSuggested = async (s: typeof SUGGESTED[number]) => {
    await api.post('/api/chores', { ...s, next_due: iso(new Date()) })
    load()
  }

  const existing = new Set(chores?.map((c) => c.name.toLowerCase()))
  return (
    <>
      <div className="toolbar">
        <h1>Upkeep</h1>
        <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => setAdding(!adding)}>{adding ? 'Close' : '+ Add reminder'}</button>
      </div>
      {error && <div className="error">{error}</div>}
      {adding && <ChoreForm items={items} vehicles={vehicles} onDone={() => { setAdding(false); load() }} />}

      {chores && chores.length === 0 && !adding && (
        <section className="glass card">
          <h2>Start with a few common ones</h2>
          <div className="muted small">Each starts as due today. Mark it done when you've done it and the next date is set for you.</div>
        </section>
      )}

      <section className="glass card" style={{ padding: '6px 0' }}>
        {chores?.map((c) => (
          <div key={c.id}>
            <div className="tx">
              <span className={'status-dot ' + c.status} aria-hidden="true" />
              <div className="who">
                <div className="name">{c.name}</div>
                <div className={'raw ' + (c.status === 'overdue' ? 'up' : c.status === 'soon' ? 'warn-text' : '')}>
                  {dueText(c)} · {every(c)}{c.last_done ? ` · last done ${nice(c.last_done)}` : ''}{c.item ? ` · uses 1 ${c.item}` : ''}{c.miles_left !== null ? ` · ${c.miles_left <= 0 ? `${(-c.miles_left).toLocaleString()} miles over` : `${c.miles_left.toLocaleString()} miles left`} on ${c.vehicle}` : ''}
                </div>
              </div>
              <div className="ctl">
                <button className="btn" onClick={() => done(c)}>Done</button>
                <button className="btn plain" onClick={() => setEditing(editing === c.id ? null : c.id)}>Edit</button>
              </div>
            </div>
            {editing === c.id && (
              <div style={{ padding: '0 20px 16px' }}>
                <ChoreForm items={items} vehicles={vehicles} chore={c} onDone={() => { setEditing(null); load() }} onDelete={() => remove(c)} />
              </div>
            )}
          </div>
        ))}
        {chores && chores.length === 0 && <div className="empty">No reminders yet.</div>}
      </section>

      {SUGGESTED.some((s) => !existing.has(s.name.toLowerCase())) && (
        <section className="glass card">
          <h2>Suggestions</h2>
          <div className="form">
            {SUGGESTED.filter((s) => !existing.has(s.name.toLowerCase())).map((s) => (
              <button key={s.name} className="btn dashed small" onClick={() => addSuggested(s)}>+ {s.name} · {every(s).toLowerCase()}</button>
            ))}
          </div>
        </section>
      )}
    </>
  )
}

function ChoreForm({ items, vehicles, chore, onDone, onDelete }: { items: ItemLite[]; vehicles: Vehicle[]; chore?: Chore; onDone: () => void; onDelete?: () => void }) {
  const [f, setF] = useState({
    name: chore?.name ?? '', every_n: String(chore?.every_n ?? 3), every_unit: chore?.every_unit ?? 'months',
    next_due: chore?.next_due ?? iso(new Date()), notes: chore?.notes ?? '', item_id: chore?.item_id ? String(chore.item_id) : '',
    vehicle_id: chore?.vehicle_id ? String(chore.vehicle_id) : '', every_miles: chore?.every_miles ? String(chore.every_miles) : '',
    last_miles: chore?.last_miles ? String(chore.last_miles) : '',
  })
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const body = { name: f.name, every_n: Number(f.every_n), every_unit: f.every_unit, next_due: f.next_due, notes: f.notes,
      item_id: f.item_id ? Number(f.item_id) : undefined, clear_item: !f.item_id,
      vehicle_id: f.vehicle_id ? Number(f.vehicle_id) : undefined, every_miles: f.every_miles ? Number(f.every_miles) : undefined,
      last_miles: f.last_miles ? Number(f.last_miles) : undefined, clear_vehicle: !f.vehicle_id }
    try {
      if (chore) await api.patch(`/api/chores/${chore.id}`, body)
      else await api.post('/api/chores', body)
      onDone()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className={chore ? 'form' : 'glass card'} onSubmit={submit}>
      <div className="form">
        <label className="field">What<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required placeholder="Change HVAC filter" /></label>
        <label className="field">Every<input type="number" min={1} value={f.every_n} onChange={(e) => setF({ ...f, every_n: e.target.value })} style={{ width: 80 }} /></label>
        <label className="field">&nbsp;<select value={f.every_unit} onChange={(e) => setF({ ...f, every_unit: e.target.value })}>
          <option value="days">days</option><option value="weeks">weeks</option><option value="months">months</option></select></label>
        <label className="field">Next due<input type="date" value={f.next_due} onChange={(e) => setF({ ...f, next_due: e.target.value })} /></label>
        <label className="field">Uses up one<select value={f.item_id} onChange={(e) => setF({ ...f, item_id: e.target.value })}>
          <option value="">(nothing)</option>{items.map((i) => <option key={i.id} value={i.id}>{i.name} ({i.quantity} left)</option>)}</select></label>
      </div>
      {vehicles.length > 0 && (
        <div className="form">
          <label className="field">Car (optional)<select value={f.vehicle_id} onChange={(e) => setF({ ...f, vehicle_id: e.target.value })}>
            <option value="">(not a car task)</option>{vehicles.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
          {f.vehicle_id && <>
            <label className="field">…or every (miles)<input type="number" min={1} value={f.every_miles} onChange={(e) => setF({ ...f, every_miles: e.target.value })} placeholder="5000" style={{ width: 110 }} /></label>
            <label className="field">Last done at (miles)<input type="number" min={0} value={f.last_miles} onChange={(e) => setF({ ...f, last_miles: e.target.value })}
              placeholder={String(vehicles.find((v) => String(v.id) === f.vehicle_id)?.odometer ?? '')} style={{ width: 130 }} /></label>
            <span className="small muted" style={{ alignSelf: 'center' }}>Due by date or miles, whichever comes first.</span>
          </>}
        </div>
      )}
      <label className="field">Notes (filter size, model number…)<input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
      <div className="form">
        <button className="btn">{chore ? 'Save' : 'Add reminder'}</button>
        {onDelete && <button type="button" className="btn danger" onClick={onDelete}>Delete</button>}
      </div>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
