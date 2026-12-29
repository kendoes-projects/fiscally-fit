import { useEffect, useState } from 'react'
import { api } from '../api'
import { when } from '../format'

type Event = { at: string | null; ok: boolean; method: string; device: string; ip: string | null; note: string | null }
type Sec = { idle_minutes: number; lock_minutes: number; pin_set: boolean; new_device_alert: boolean
  idle_choices: Record<string, string>; lock_choices: Record<string, string>; history: Event[] }

export default function SecuritySection() {
  const [s, setS] = useState<Sec | null>(null)
  const [pinForm, setPinForm] = useState<{ password: string; pin: string } | null>(null)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const load = () => api.get<Sec>('/api/auth/security').then(setS).catch((e) => setError((e as Error).message))
  useEffect(() => { load() }, [])
  if (!s) return null

  const run = async (f: () => Promise<unknown>, done: string) => {
    setMsg(''); setError('')
    try { await f(); setMsg(done); load() } catch (e) { setError((e as Error).message) }
  }
  const save = (patch: Partial<Sec>) => run(() => api.put('/api/auth/security', patch), 'Saved.')
  const savePin = (remove = false) => pinForm && run(async () => {
    await api.post('/api/auth/pin', { password: pinForm.password, pin: remove ? null : pinForm.pin })
    setPinForm(null)
  }, remove ? 'PIN removed.' : 'PIN saved. Fiscally Fit locks itself after the time you picked.')
  const everywhere = () => {
    if (!confirm('Sign out every other phone and computer? This one stays signed in.')) return
    run(() => api.post('/api/auth/signout-all'), 'Every other device is signed out.')
  }

  return (
    <section className="glass card">
      <h2>Sign-in &amp; security</h2>
      <div className="small muted">Your receipt photos, Home info files and notes are stored encrypted. These settings control how long
        you stay signed in on each device.</div>
      <div className="form-row">
        <label className="field">Sign out after no activity for
          <select value={s.idle_minutes} onChange={(e) => save({ idle_minutes: Number(e.target.value) })}>
            {Object.entries(s.idle_choices).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select></label>
        <label className="field">Lock with PIN after
          <select value={s.lock_minutes} disabled={!s.pin_set} onChange={(e) => save({ lock_minutes: Number(e.target.value) })}>
            {Object.entries(s.lock_choices).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select></label>
      </div>
      <div className="small muted">Every sign-in also ends after 30 days. The PIN lock is handy on a phone: you stay signed in, but
        anyone picking it up needs your PIN. Five wrong PINs sign you out.</div>
      {pinForm ? (
        <div className="form-row">
          <label className="field">Your password<input type="password" autoComplete="current-password" value={pinForm.password}
            onChange={(e) => setPinForm({ ...pinForm, password: e.target.value })} /></label>
          <label className="field">New PIN (4–8 digits)<input inputMode="numeric" autoComplete="off" maxLength={8} value={pinForm.pin}
            onChange={(e) => setPinForm({ ...pinForm, pin: e.target.value.replace(/\D/g, '') })} /></label>
          <button className="btn" onClick={() => savePin()} disabled={pinForm.pin.length < 4 || !pinForm.password}>Save PIN</button>
          {s.pin_set && <button className="btn plain" onClick={() => savePin(true)} disabled={!pinForm.password}>Remove PIN</button>}
          <button className="btn plain" onClick={() => setPinForm(null)}>Cancel</button>
        </div>
      ) : (
        <div className="form">
          <button className="btn plain" onClick={() => setPinForm({ password: '', pin: '' })}>{s.pin_set ? 'Change or remove PIN' : 'Set a PIN'}</button>
          {s.pin_set && <button className="btn plain" onClick={() => api.post('/api/auth/lock').then(() => window.dispatchEvent(new Event('ledger:locked')))}>Lock now</button>}
          <button className="btn danger" onClick={everywhere}>Sign out everywhere</button>
        </div>
      )}
      <label className="check"><input type="checkbox" checked={s.new_device_alert} onChange={(e) => save({ new_device_alert: e.target.checked })} />
        Phone notification when a new device signs in (uses Phone notifications)</label>

      <h3 style={{ margin: '6px 0 0', fontSize: 14 }}>Recent sign-ins</h3>
      <div className="list small login-history">
        {s.history.length === 0 && <div className="muted">Nothing yet.</div>}
        {s.history.map((e, i) => (
          <div className="item" key={i}>
            <span className={'dot ' + (e.ok ? 'ok' : 'bad')} aria-hidden />
            <span style={{ flex: 1 }}>{e.ok ? 'Signed in' : 'Failed'} · {e.device}{e.ip ? ` · ${e.ip}` : ''}
              {e.note && <span className={e.ok ? 'muted' : 'up'}> · {e.note}</span>}</span>
            <span className="muted">{e.at ? when(e.at + 'Z') : ''}</span>
          </div>
        ))}
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </section>
  )
}
