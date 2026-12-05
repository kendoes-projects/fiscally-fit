import { FormEvent, useState } from 'react'
import { api } from '../api'

export default function Login({ setupNeeded, demo = false, onDone }: { setupNeeded: boolean; demo?: boolean; onDone: () => void }) {
  const [username, setUsername] = useState(demo ? 'alex' : '')
  const [password, setPassword] = useState(demo ? 'demo-password' : '')
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [needCode, setNeedCode] = useState(false)
  const [code, setCode] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.post(setupNeeded ? '/api/auth/setup' : '/api/auth/login', { username, password, ...(needCode ? { code } : {}) })
      if (setupNeeded && name.trim()) await api.patch('/api/me', { display_name: name.trim() })
      onDone()
    } catch (err) {
      const msg = (err as Error).message
      if (msg === 'code_required') { setNeedCode(true); setError('') } else setError(msg)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="ambient"><span className="o1" /><span className="o2" /></div>
      <div className="center">
        <form className="glass auth" onSubmit={submit}>
          <div className="card-fan" aria-hidden>
            <svg viewBox="0 0 300 170" fill="none"><path d="M40 120 C 10 60, 90 10, 150 30 S 290 40, 262 120 S 140 175, 120 140" stroke="currentColor" strokeWidth="1.5" strokeDasharray="4 6" /></svg>
            <i /><i /><i />
          </div>
          <h1>Fiscally Fit</h1>
          {demo && <div className="glass banner info small">Demo mode: everything here is made-up example data. Sign in as <b>alex</b> (or <b>sam</b>) with the password <b>demo-password</b>.</div>}
          <p className="muted" style={{ margin: 0 }}>
            {setupNeeded ? 'Create the admin login. You can invite other people afterwards.' : 'Sign in to continue.'}
          </p>
          {setupNeeded && <label className="field">Your name (shown on the House side)
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Alex" /></label>}
          <label className="field">Username
            <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>
          <label className="field">Password
            <input type="password" autoComplete={setupNeeded ? 'new-password' : 'current-password'} value={password}
              onChange={(e) => setPassword(e.target.value)} required minLength={setupNeeded ? 8 : undefined} />
          </label>
          {needCode && <label className="field">Code from your authenticator app
            <input autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
              placeholder="123456" required style={{ letterSpacing: 3, fontSize: 18 }} />
            <span className="small muted">Lost your phone? Enter one of your backup codes (like 1234-5678) instead.</span></label>}
          {error && <div className="error">{error}</div>}
          <button className="btn" disabled={busy}>{setupNeeded ? 'Create login' : needCode ? 'Verify' : 'Sign in'}</button>
        </form>
      </div>
    </>
  )
}
