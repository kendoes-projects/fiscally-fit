import { useEffect, useState } from 'react'
import { api } from '../api'

/** Shown when Fiscally Fit has locked itself after a while without use. Your PIN opens it again; 5 wrong PINs sign you out. */
export default function LockScreen({ name, onUnlocked }: { name: string; onUnlocked: () => void }) {
  const [pin, setPin] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (value: string) => {
    if (busy || value.length < 4) return
    setBusy(true); setError('')
    try {
      await api.post('/api/auth/unlock', { pin: value })
      onUnlocked()
    } catch (e) {
      setError((e as Error).message); setPin('')
      if ((e as { status?: number }).status === 401) window.location.reload()
    } finally { setBusy(false) }
  }
  const press = (d: string) => setPin((p) => (p.length < 8 ? p + d : p))
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (/^\d$/.test(e.key)) press(e.key)
      else if (e.key === 'Backspace') setPin((p) => p.slice(0, -1))
      else if (e.key === 'Enter') submit(pin)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  const signOut = async () => { await api.post('/api/auth/logout').catch(() => {}); window.location.reload() }

  return (
    <>
      <div className="ambient"><span className="o1" /><span className="o2" /></div>
      <div className="center">
        <div className="glass lock">
          <div className="lock-icon" aria-hidden>
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><rect x="4" y="11" width="16" height="10" rx="2.5" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg>
          </div>
          <h1>Fiscally Fit is locked</h1>
          <div className="muted small">Hi {name}. Enter your PIN to carry on.</div>
          <div className="pin-dots" aria-label={`${pin.length} digits entered`}>
            {Array.from({ length: Math.max(4, pin.length) }).map((_, i) => <span key={i} className={i < pin.length ? 'on' : ''} />)}
          </div>
          {error && <div className="error small">{error}</div>}
          <div className="pin-pad">
            {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((d) => <button key={d} type="button" onClick={() => press(d)}>{d}</button>)}
            <button type="button" className="ghost" onClick={() => setPin((p) => p.slice(0, -1))} aria-label="Delete">⌫</button>
            <button type="button" onClick={() => press('0')}>0</button>
            <button type="button" className="go" disabled={busy || pin.length < 4} onClick={() => submit(pin)} aria-label="Unlock">→</button>
          </div>
          <button type="button" className="btn plain small" onClick={signOut}>Sign out instead</button>
        </div>
      </div>
    </>
  )
}
