import { FormEvent, useCallback, useEffect, useState } from 'react'
import { api, Rule, GROUPS } from '../api'
import { useApp } from '../App'

const KIND_LABEL: Record<string, string> = { expense: 'Spending', income: 'Income', transfer: 'Transfer (ignored in stats)', contribution: 'Contribution (money put in)' }

export default function Rules() {
  const { book, categories, reloadCategories, people } = useApp()
  const [rules, setRules] = useState<Rule[]>([])
  const [form, setForm] = useState({ pattern: '', match: 'contains', category_id: '', split: '', contributor: '' })
  const [cat, setCat] = useState({ name: '', kind: 'expense', color: '#0091FF' })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => { api.get<Rule[]>('/api/rules', { book }).then(setRules) }, [book])
  useEffect(load, [load])

  const addRule = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      const r = await api.post<{ applied: number }>('/api/rules', {
        book, pattern: form.pattern, match: form.match, category_id: form.category_id ? Number(form.category_id) : null,
        split: form.split || null, contributor: form.contributor || null,
      })
      setMsg(`Rule added — it sorted ${r.applied} existing transaction${r.applied === 1 ? '' : 's'}.`)
      setForm({ ...form, pattern: '' })
      load()
    } catch (err) { setError((err as Error).message) }
  }
  const addCategory = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.post('/api/categories', { book, ...cat })
      setCat({ ...cat, name: '' })
      reloadCategories()
    } catch (err) { setError((err as Error).message) }
  }
  const removeRule = async (id: number) => { await api.del(`/api/rules/${id}`); load() }
  const removeCat = async (id: number, name: string) => {
    if (!confirm(`Delete "${name}"? Transactions in it become uncategorized.`)) return
    await api.del(`/api/categories/${id}`)
    reloadCategories()
  }

  return (
    <>
      <h1>Rules &amp; categories</h1>
      {error && <div className="error">{error}</div>}
      <form className="glass card" onSubmit={addRule}>
        <h2>Add a rule</h2>
        <p className="muted small" style={{ margin: 0 }}>Rules run on every new transaction. Your own edits always win over rules.</p>
        <div className="form">
          <label className="field">When the description<select value={form.match} onChange={(e) => setForm({ ...form, match: e.target.value })}>
            <option value="contains">contains</option><option value="starts">starts with</option><option value="regex">matches (regex)</option></select></label>
          <label className="field">Text<input value={form.pattern} onChange={(e) => setForm({ ...form, pattern: e.target.value })} required /></label>
          <label className="field">Category<select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
            <option value="">(leave as is)</option>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
          {book === 'house' && <>
            <label className="field">Split<select value={form.split} onChange={(e) => setForm({ ...form, split: e.target.value })}>
              <option value="">(leave as is)</option><option value="shared">50/50</option><option value="a">{people.a} only</option><option value="b">{people.b} only</option></select></label>
            <label className="field">Deposit from<select value={form.contributor} onChange={(e) => setForm({ ...form, contributor: e.target.value })}>
              <option value="">(not a deposit)</option><option value="a">{people.a}</option><option value="b">{people.b}</option></select></label>
          </>}
          <button className="btn">Add rule</button>
        </div>
        {msg && <div className="good small">{msg}</div>}
      </form>

      <section className="glass card">
        <h2>Rules</h2>
        {rules.length === 0 && <div className="muted small">No rules yet. Categorize a transaction and choose "Make it a rule".</div>}
        <div className="list">
          {rules.map((r) => (
            <div className="item" key={r.id}>
              <span style={{ flex: 1 }}>Description {r.match === 'starts' ? 'starts with' : r.match === 'regex' ? 'matches' : 'contains'} <b>{r.pattern}</b>
                {r.category && <> → {r.category}</>}
                {r.move_house && <> → moves to House{r.house_category ? ` (${r.house_category})` : ''}</>}
                {r.split && r.split !== 'shared' && <> · {people[r.split as 'a' | 'b']} only</>}
                {r.split === 'shared' && <> · 50/50</>}
                {r.contributor && <> · deposit from {people[r.contributor as 'a' | 'b']}</>}</span>
              <button className="btn danger" onClick={() => removeRule(r.id)}>Delete</button>
            </div>
          ))}
        </div>
      </section>

      <section className="glass card">
        <h2>Categories</h2>
        <div className="list">
          {categories.map((c) => <CategoryRow key={c.id} c={c} onRemove={() => removeCat(c.id, c.name)} onSaved={reloadCategories} />)}
        </div>
        <form className="form" onSubmit={addCategory}>
          <label className="field">New category<input value={cat.name} onChange={(e) => setCat({ ...cat, name: e.target.value })} required /></label>
          <label className="field">Counts as<select value={cat.kind} onChange={(e) => setCat({ ...cat, kind: e.target.value })}>
            {Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label className="field">Color<input type="color" value={cat.color} onChange={(e) => setCat({ ...cat, color: e.target.value })} style={{ width: 60, padding: 4 }} /></label>
          <button className="btn plain">Add category</button>
        </form>
      </section>
    </>
  )
}

function CategoryRow({ c, onRemove, onSaved }: { c: { id: number; name: string; color: string; kind: string; group: string | null }; onRemove: () => void; onSaved: () => void }) {
  const [edit, setEdit] = useState(false)
  const [f, setF] = useState({ name: c.name, color: c.color, kind: c.kind, group: c.group ?? '' })
  const [error, setError] = useState('')
  const save = async (e: FormEvent) => {
    e.preventDefault()
    try { await api.patch(`/api/categories/${c.id}`, f); setEdit(false); onSaved() } catch (err) { setError((err as Error).message) }
  }
  if (edit) return (
    <form className="item" onSubmit={save}>
      <input type="color" value={f.color} onChange={(e) => setF({ ...f, color: e.target.value })} style={{ width: 50, padding: 4 }} aria-label="Color" />
      <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} aria-label="Name" style={{ flex: 1 }} />
      <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Counts as">
        {Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <select value={f.group} onChange={(e) => setF({ ...f, group: e.target.value })} aria-label="Group">
        <option value="">No group</option>{GROUPS.map((g) => <option key={g}>{g}</option>)}</select>
      <button className="btn small">Save</button><button type="button" className="btn plain small" onClick={() => setEdit(false)}>Cancel</button>
      {error && <span className="error">{error}</span>}
    </form>
  )
  return (
    <div className="item">
      <span style={{ flex: 1 }}><span className="dot" style={{ background: c.color }} />{c.name}</span>
      <span className="muted small">{c.group ? `${c.group} · ` : ''}{KIND_LABEL[c.kind]}</span>
      <button className="btn plain small" onClick={() => setEdit(true)}>Edit</button>
      <button className="btn danger small" onClick={onRemove}>Delete</button>
    </div>
  )
}
