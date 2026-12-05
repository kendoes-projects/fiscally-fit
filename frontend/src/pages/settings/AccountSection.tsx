import { FormEvent, useState } from 'react'
import { api } from '../../api'
import { useApp } from '../../App'

export function AccountSection() {
  const { me, reloadAuth } = useApp()
  const [name, setName] = useState(me.display_name)
  const [pw, setPw] = useState({ current: '', next: '' })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const save = async (e: FormEvent) => {
    e.preventDefault()
    setMsg(''); setError('')
    try {
      await api.patch('/api/me', { display_name: name, ...(pw.next ? { current_password: pw.current, new_password: pw.next } : {}) })
      setPw({ current: '', next: '' })
      setMsg('Saved.')
      reloadAuth()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="glass card" onSubmit={save}>
      <h2>Your account</h2>
      <div className="small muted">Signed in as @{me.username}{me.is_admin ? ' · admin' : ''}{me.house_access ? ' · House side' : ''}. Each person's bank connection and Personal side are their own.</div>
      <div className="form">
        <label className="field">Your name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field">Current password<input type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
        <label className="field">New password<input type="password" autoComplete="new-password" minLength={8} value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></label>
        <button className="btn">Save</button>
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </form>
  )
}
