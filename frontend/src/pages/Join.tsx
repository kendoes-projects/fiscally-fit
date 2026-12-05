import { FormEvent, useEffect, useState } from 'react'

export default function Join({ token }: { token: string }) {
  const [info, setInfo] = useState<{ kind: string; note: string | null; username: string | null; house_access: boolean } | null>(null)
  const [error, setError] = useState('')
  const [f, setF] = useState({ username: '', display_name: '', password: '', confirm: '' })
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    fetch(`/api/join/${token}`).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); return r.json() })
      .then((x) => { setInfo(x); setF((f) => ({ ...f, display_name: x.note ?? '' })) }).catch((e) => setError(e.message))
  }, [token])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (f.password !== f.confirm) { setError("The passwords don't match"); return }
    setBusy(true); setError('')
    const res = await fetch(`/api/join/${token}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: f.username, display_name: f.display_name, password: f.password }) })
    if (res.ok) { window.location.href = '/' } else { setError((await res.json()).detail); setBusy(false) }
  }

  return (
    <>
      <div className="ambient"><span className="o1" /><span className="o2" /></div>
      <div className="center">
        <form className="glass auth" onSubmit={submit}>
          <img className="art" src="/art/secure.webp" alt="" width={280} height={180} />
          <h1>Fiscally Fit</h1>
          {!info && <div>{error || 'Checking your link…'}</div>}
          {info?.kind === 'reset' && <>
            <p className="muted" style={{ margin: 0 }}>Set a new password for <b>{info.username}</b>.</p>
          </>}
          {info?.kind === 'join' && <>
            <p className="muted" style={{ margin: 0 }}>You've been invited{info.house_access ? ' — including the shared House side' : ''}. Your Personal side is private to you.</p>
            <label className="field">Your name<input value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} required /></label>
            <label className="field">Username<input autoComplete="username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} required /></label>
          </>}
          {info && <>
            <label className="field">Password<input type="password" autoComplete="new-password" minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
            <label className="field">Password again<input type="password" autoComplete="new-password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} required /></label>
            {error && <div className="error">{error}</div>}
            <button className="btn" disabled={busy}>{info.kind === 'reset' ? 'Save password' : 'Create my account'}</button>
          </>}
        </form>
      </div>
    </>
  )
}
