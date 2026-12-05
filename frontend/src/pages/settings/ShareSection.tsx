import { useEffect, useState } from 'react'
import { api } from '../../api'

export function ShareSection() {
  const [links, setLinks] = useState<{ id: number; label: string; can_edit: boolean; path: string }[]>([])
  const [label, setLabel] = useState('Shared link')
  const [copied, setCopied] = useState('')
  const load = () => { api.get<typeof links>('/api/shares').then(setLinks) }
  useEffect(load, [])
  const create = async () => { await api.post('/api/shares', { label, can_edit: true }); load() }
  const remove = async (id: number) => { if (confirm('Turn off this link? Anyone using it will lose access.')) { await api.del(`/api/shares/${id}`); load() } }
  const copy = async (path: string) => {
    const url = window.location.origin + path
    try { await navigator.clipboard.writeText(url); setCopied(path) } catch { prompt('Copy this link:', url) }
  }
  return (
    <section className="glass card">
      <h2>Share the House side</h2>
      <div className="small muted">A private link for the person you share the household with: this month's bills and who owes what, the shopping list (they can add things and check them off) and upkeep reminders.
        It never shows your Personal side. Anyone with the link can open it, so share it only with them. If the app is reachable from outside your home, keep it behind an access gate such as Cloudflare Access.</div>
      <div className="list">
        {links.map((l) => (
          <div className="item" key={l.id}>
            <span style={{ flex: 1 }}>{l.label}</span>
            <button className="btn plain small" onClick={() => copy(l.path)}>{copied === l.path ? 'Copied' : 'Copy link'}</button>
            <a className="btn plain small" style={{ display: 'grid', placeItems: 'center' }} href={l.path} target="_blank" rel="noreferrer">Open</a>
            <button className="btn danger small" onClick={() => remove(l.id)}>Turn off</button>
          </div>
        ))}
      </div>
      <div className="form">
        <input value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Who is it for" />
        <button className="btn plain" onClick={create}>Make a link</button>
      </div>
    </section>
  )
}
