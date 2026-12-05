import { useCallback, useEffect, useState } from 'react'
import { api, InviteT, Me } from '../api'
import { useApp } from '../App'

const SLOT: Record<string, string> = { a: 'Split spot 1', b: 'Split spot 2' }

export default function People() {
  const { me, reloadAuth } = useApp()
  const [users, setUsers] = useState<Me[]>([])
  const [invites, setInvites] = useState<InviteT[]>([])
  const [form, setForm] = useState({ note: '', house: false, slot: '' })
  const [link, setLink] = useState<{ path: string; what: string } | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get<{ users: Me[]; invites: InviteT[] }>('/api/users').then((r) => { setUsers(r.users); setInvites(r.invites) }).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const patch = async (u: Me, body: Record<string, unknown>) => {
    setError('')
    try { await api.patch(`/api/users/${u.id}`, body); load(); reloadAuth() } catch (e) { setError((e as Error).message) }
  }
  const invite = async () => {
    const r = await api.post<{ path: string }>('/api/invites', { note: form.note, house_access: form.house, house_slot: form.house && form.slot ? form.slot : null })
    setLink({ path: r.path, what: `Invite${form.note ? ` for ${form.note}` : ''}` })
    setForm({ note: '', house: false, slot: '' })
    load()
  }
  const reset = async (u: Me) => {
    const r = await api.post<{ path: string }>(`/api/users/${u.id}/reset`)
    setLink({ path: r.path, what: `Password reset for ${u.display_name}` })
    load()
  }
  const remove = async (u: Me) => {
    if (!confirm(`Remove ${u.display_name}? This deletes everything on their Personal side. Shared House data stays.`)) return
    await api.del(`/api/users/${u.id}`)
    load()
  }
  const copy = async (path: string) => {
    const url = window.location.origin + path
    try { await navigator.clipboard.writeText(url) } catch { prompt('Copy this link:', url) }
  }

  return (
    <>
      <h1>People</h1>
      <div className="small muted">Everyone has their own login and a private Personal side — not even you can see it. You choose who also gets the shared House side.
        The two people in the bill split are shown as split spots 1 and 2.</div>
      {error && <div className="error">{error}</div>}
      {link && (
        <div className="glass banner info">
          <span>{link.what}: <code style={{ wordBreak: 'break-all' }}>{window.location.origin + link.path}</code> — works once, send it privately.</span>
          <button className="btn" onClick={() => copy(link.path)}>Copy link</button>
        </div>
      )}

      <section className="glass card" style={{ padding: '6px 0' }}>
        {users.map((u) => (
          <div className="tx" key={u.id}>
            <div className="who">
              <div className="name">{u.display_name} <span className="muted small">@{u.username}</span>
                {u.is_admin && <span className="tag">admin</span>} {!u.active && <span className="tag tag-warn">turned off</span>} {u.id === me.id && <span className="tag">you</span>}</div>
              <div className="raw">{u.house_access ? `House side${u.house_slot ? ` · ${SLOT[u.house_slot]} in the bill split` : ' · not in the bill split'}` : 'Personal side only'}</div>
            </div>
            <div className="ctl">
              <label className="small" style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <input type="checkbox" checked={u.house_access} onChange={(e) => patch(u, { house_access: e.target.checked })} style={{ minHeight: 0 }} /> House</label>
              {u.house_access && (
                <select aria-label="Bill split" value={u.house_slot ?? ''} onChange={(e) => patch(u, e.target.value ? { house_slot: e.target.value } : { clear_slot: true })} style={{ minHeight: 32 }}>
                  <option value="">Not in split</option><option value="a">Split spot 1</option><option value="b">Split spot 2</option></select>
              )}
              {u.id !== me.id && <>
                <button className="btn plain small" onClick={() => patch(u, { is_admin: !u.is_admin })}>{u.is_admin ? 'Remove admin' : 'Make admin'}</button>
                <button className="btn plain small" onClick={() => patch(u, { active: !u.active })}>{u.active ? 'Turn off' : 'Turn on'}</button>
                <button className="btn plain small" onClick={() => reset(u)}>Reset password</button>
                {u.two_step && <button className="btn plain small" title="For a lost phone: they sign in with just their password, then set it up again"
                  onClick={async () => { if (confirm(`Turn off two-step login for ${u.display_name}? Do this if they lost their phone.`)) { await api.post(`/api/users/${u.id}/reset-two-step`); load() } }}>Reset two-step</button>}
                <button className="btn danger small" onClick={() => remove(u)}>Remove</button>
              </>}
            </div>
          </div>
        ))}
      </section>

      <section className="glass card">
        <h2>Invite someone</h2>
        <div className="form">
          <label className="field">Who it's for (just a note)<input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="e.g. Sam" /></label>
          <label className="small" style={{ display: 'flex', gap: 8, alignItems: 'center', alignSelf: 'center' }}>
            <input type="checkbox" checked={form.house} onChange={(e) => setForm({ ...form, house: e.target.checked })} style={{ minHeight: 0 }} /> Give House access</label>
          {form.house && <label className="field">Bill split<select value={form.slot} onChange={(e) => setForm({ ...form, slot: e.target.value })}>
            <option value="">Not in split</option><option value="a">Split spot 1</option><option value="b">Split spot 2</option></select></label>}
          <button className="btn" onClick={invite}>Make invite link</button>
        </div>
        <div className="small muted">They open the link, pick a username and password, and they're in. Links expire after 7 days.</div>
        {invites.length > 0 && <div className="list small">{invites.map((i) => (
          <div className="item" key={i.id}>
            <span style={{ flex: 1 }}>{i.kind === 'reset' ? 'Password reset' : 'Invite'}{i.note ? ` · ${i.note}` : ''}{i.house_access ? ' · House' : ''} · expires {new Date(i.expires_at).toLocaleDateString()}</span>
            <button className="btn plain small" onClick={() => copy(i.path)}>Copy link</button>
            <button className="btn danger small" onClick={async () => { await api.del(`/api/invites/${i.id}`); load() }}>Cancel</button>
          </div>
        ))}</div>}
      </section>
    </>
  )
}
