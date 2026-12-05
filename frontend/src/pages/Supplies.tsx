import { ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { shrink, uploadReceipt } from '../images'

export interface Item {
  id: number; name: string; category: string; quantity: number; unit: string | null; low_at: number | null
  on_list: boolean; notes: string | null; needs_buying: boolean; photo_url: string | null
}
const CATEGORIES = ['Groceries', 'Cleaning', 'Pets', 'Bathroom', 'Kitchen', 'Household', 'Filters & parts']

const qty = (i: Item) => `${Number.isInteger(i.quantity) ? i.quantity : i.quantity.toFixed(1)}${i.unit ? ' ' + i.unit : ''}`

export default function Supplies() {
  const { reloadHome } = useApp()
  const [items, setItems] = useState<Item[] | null>(null)
  const [tab, setTab] = useState<'all' | 'list'>('all')
  const [q, setQ] = useState('')
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Item | null>(null)
  const [quick, setQuick] = useState('')
  const [error, setError] = useState('')

  const [askReceipt, setAskReceipt] = useState<string[]>([])
  const [receiptMsg, setReceiptMsg] = useState('')
  useEffect(() => {
    const on = (e: Event) => setAskReceipt((xs) => [...new Set([...xs, (e as CustomEvent<string>).detail])])
    window.addEventListener('ledger:bought', on)
    return () => window.removeEventListener('ledger:bought', on)
  }, [])
  const sendReceipt = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    try {
      await uploadReceipt(f, undefined, `Shopping: ${askReceipt.join(', ')}`)
      setReceiptMsg('Receipt saved. It will be read overnight.')
      setAskReceipt([])
    } catch (err) { setError((err as Error).message) }
  }

  const load = useCallback(() => {
    api.get<Item[]>('/api/items').then(setItems).catch((e) => setError(e.message))
    reloadHome()
  }, [reloadHome])
  useEffect(load, [load])

  const replace = (it: Item) => setItems((xs) => xs && xs.map((x) => (x.id === it.id ? it : x)))
  const bump = async (i: Item, delta: number) => {
    replace({ ...i, quantity: Math.max(0, i.quantity + delta) })
    replace(await api.post<Item>(`/api/items/${i.id}/adjust`, { delta }))
    reloadHome()
  }
  const quickAdd = async (e: FormEvent) => {
    e.preventDefault()
    if (!quick.trim()) return
    const match = items?.find((i) => i.name.toLowerCase() === quick.trim().toLowerCase())
    if (match) await api.patch(`/api/items/${match.id}`, { on_list: true })
    else await api.post('/api/items', { name: quick, category: 'Groceries', on_list: true })
    setQuick('')
    load()
  }

  const shopping = items?.filter((i) => i.needs_buying) ?? []
  const shown = useMemo(() => {
    const base = tab === 'list' ? shopping : items ?? []
    return base.filter((i) => !q || i.name.toLowerCase().includes(q.toLowerCase()))
  }, [items, tab, q, shopping])
  const groups = useMemo(() => {
    const g: Record<string, Item[]> = {}
    for (const i of shown) (g[i.category] ||= []).push(i)
    return Object.entries(g).sort(([a], [b]) => a.localeCompare(b))
  }, [shown])

  return (
    <>
      <div className="toolbar">
        <h1>Supplies &amp; groceries</h1>
        <div className="form">
          <div className="seg">
            <button className={tab === 'all' ? 'on' : ''} onClick={() => setTab('all')}>Everything</button>
            <button className={tab === 'list' ? 'on' : ''} onClick={() => setTab('list')}>Shopping list ({shopping.length})</button>
          </div>
          <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => { setAdding(!adding); setEditing(null) }}>{adding ? 'Close' : '+ Add item'}</button>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      {askReceipt.length > 0 && (
        <div className="glass banner info" role="status">
          <span>Bought {askReceipt.join(', ')}. Got the receipt? Snap it now so it's tracked.</span>
          <span className="form">
            <label className="btn" style={{ display: 'grid', placeItems: 'center' }}>Add receipt
              <input type="file" accept="image/*" capture="environment" onChange={sendReceipt} style={{ display: 'none' }} /></label>
            <button className="btn plain" onClick={() => setAskReceipt([])}>No receipt</button>
          </span>
        </div>
      )}
      {receiptMsg && <div className="good small">{receiptMsg}</div>}
      {(adding || editing) && <ItemForm item={editing ?? undefined} onDone={() => { setAdding(false); setEditing(null); load() }} />}

      <form className="glass card form" onSubmit={quickAdd} style={{ flexDirection: 'row' }}>
        <input value={quick} onChange={(e) => setQuick(e.target.value)} placeholder="Out of something? e.g. eggs" aria-label="Add to shopping list" style={{ flex: 1, minWidth: 200 }} />
        <button className="btn plain">Add to list</button>
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" aria-label="Search items" style={{ width: 180 }} />
      </form>

      {items && shown.length === 0 && (
        <div className="glass card empty">{tab === 'list' ? 'Nothing to buy right now.' : 'No items yet. Add things you keep around the house, like bleach or cat litter.'}</div>
      )}
      {groups.map(([cat, list]) => (
        <section key={cat} className="glass card">
          <h2>{cat}</h2>
          <div className="item-grid">
            {list.map((i) => (
              <div key={i.id} className={'item-card' + (i.needs_buying ? ' low' : '')}>
                <button className="item-photo" onClick={() => { setEditing(i); setAdding(false); window.scrollTo({ top: 0, behavior: 'smooth' }) }} aria-label={`Edit ${i.name}`}>
                  {i.photo_url ? <img src={i.photo_url} alt="" /> : <span className="muted small">+ photo</span>}
                </button>
                <div className="item-body">
                  <div className="item-name">{i.name}</div>
                  <div className={'small ' + (i.needs_buying ? 'up' : 'muted')}>
                    {qty(i)}{i.needs_buying ? (i.on_list && (i.low_at === null || i.quantity > i.low_at) ? ' · on the list' : ' · running low') : ''}
                  </div>
                  <div className="stepper">
                    <button aria-label={`Used one ${i.name}`} onClick={() => bump(i, -1)} disabled={i.quantity <= 0}>−</button>
                    <span>{Number.isInteger(i.quantity) ? i.quantity : i.quantity.toFixed(1)}</span>
                    <button aria-label={`Add one ${i.name}`} onClick={() => bump(i, 1)}>+</button>
                  </div>
                  {tab === 'list' && <BoughtButton item={i} onDone={load} />}
                </div>
              </div>
            ))}
          </div>
        </section>
      ))}
    </>
  )
}

function BoughtButton({ item, onDone }: { item: Item; onDone: () => void }) {
  const [n, setN] = useState(String(Math.max(1, (item.low_at ?? 0) + 1 - item.quantity)))
  const buy = async () => {
    await api.post(`/api/items/${item.id}/adjust`, { delta: Number(n) || 1 })
    await api.patch(`/api/items/${item.id}`, { on_list: false })
    window.dispatchEvent(new CustomEvent('ledger:bought', { detail: item.name }))
    onDone()
  }
  return (
    <div className="form" style={{ gap: 6 }}>
      <input type="number" min={1} value={n} onChange={(e) => setN(e.target.value)} aria-label="How many bought" style={{ width: 64, minHeight: 32 }} />
      <button className="btn small" onClick={buy}>Bought</button>
    </div>
  )
}

function ItemForm({ item, onDone }: { item?: Item; onDone: () => void }) {
  const [f, setF] = useState({
    name: item?.name ?? '', category: item?.category ?? 'Household', quantity: String(item?.quantity ?? 1),
    unit: item?.unit ?? '', low_at: item?.low_at === null || item?.low_at === undefined ? (item ? '' : '1') : String(item.low_at),
    notes: item?.notes ?? '',
  })
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(item?.photo_url ?? null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const fl = e.target.files?.[0] ?? null
    setFile(fl)
    if (fl) setPreview(URL.createObjectURL(fl))
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    const body = { name: f.name, category: f.category, quantity: f.quantity || '0', unit: f.unit || null, notes: f.notes,
      low_at: f.low_at === '' ? undefined : f.low_at, clear_low_at: f.low_at === '' }
    try {
      const saved = item ? await api.patch<Item>(`/api/items/${item.id}`, body) : await api.post<Item>('/api/items', body)
      if (file) {
        const fd = new FormData()
        fd.append('file', await shrink(file), 'photo.jpg')
        const res = await fetch(`/api/items/${saved.id}/photo`, { method: 'PUT', body: fd, credentials: 'same-origin' })
        if (!res.ok) throw new Error((await res.json()).detail ?? 'Photo upload failed')
      }
      onDone()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!item || !confirm(`Delete ${item.name}?`)) return
    await api.del(`/api/items/${item.id}`)
    onDone()
  }
  const removePhoto = async () => {
    if (!item) return
    await api.del(`/api/items/${item.id}/photo`)
    setPreview(null)
  }

  return (
    <form className="glass card" onSubmit={submit}>
      <h2>{item ? `Edit ${item.name}` : 'Add an item'}</h2>
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <label className="item-photo big" title="Add a photo">
          {preview ? <img src={preview} alt="" /> : <span className="muted small">Add photo</span>}
          <input type="file" accept="image/*" capture="environment" onChange={pick} style={{ display: 'none' }} />
        </label>
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 260 }}>
          <div className="form">
            <label className="field">Name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required placeholder="Bleach" /></label>
            <label className="field">Group<input list="item-cats" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} style={{ width: 150 }} />
              <datalist id="item-cats">{CATEGORIES.map((c) => <option key={c} value={c} />)}</datalist></label>
          </div>
          <div className="form">
            <label className="field">How many now<input type="number" min={0} step="any" value={f.quantity} onChange={(e) => setF({ ...f, quantity: e.target.value })} style={{ width: 100 }} /></label>
            <label className="field">Unit<input value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })} placeholder="bottles" style={{ width: 110 }} /></label>
            <label className="field">Need more at<input type="number" min={0} step="any" value={f.low_at} onChange={(e) => setF({ ...f, low_at: e.target.value })} placeholder="(never)" style={{ width: 110 }} /></label>
          </div>
          <label className="field">Notes (brand, size, where to buy)<input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
        </div>
      </div>
      <div className="form">
        <button className="btn" disabled={busy}>{busy ? 'Saving…' : item ? 'Save' : 'Add item'}</button>
        <button type="button" className="btn plain" onClick={onDone}>Cancel</button>
        {item?.photo_url && preview && <button type="button" className="btn plain" onClick={removePhoto}>Remove photo</button>}
        {item && <button type="button" className="btn danger" onClick={remove}>Delete item</button>}
      </div>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
