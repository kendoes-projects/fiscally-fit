import { useState } from 'react'
import { api } from '../../api'
import { useApp } from '../../App'

export function TwoStepSection() {
  const { me, reloadAuth } = useApp()
  const [setup, setSetup] = useState<{ secret: string; uri: string; qr: string } | null>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [pw, setPw] = useState('')
  const [asking, setAsking] = useState<'' | 'off' | 'backup'>('')
  const [error, setError] = useState('')
  if (!me) return null
  const on = !!me.two_step
  const run = async (f: () => Promise<void>) => { setError(''); try { await f() } catch (e) { setError((e as Error).message) } }
  return (
    <section className="glass card">
      <div className="toolbar"><h2>Two-step login</h2><span className={'small ' + (on ? 'good' : 'muted')}>{on ? 'On' : 'Off'}</span></div>
      <div className="small muted">After your password, Fiscally Fit also asks for a 6-digit code from an app on your phone (iPhone Passwords, Google Authenticator,
        1Password, Authy). Turn this on before you use Fiscally Fit away from home. Too many wrong tries from one place also pauses logins for 15 minutes.</div>
      {error && <div className="error">{error}</div>}
      {codes && (
        <div className="glass banner warn"><span><b>Save these backup codes somewhere safe.</b> Each one works once, if you lose your phone. They won't be shown again.
          <div className="backup-codes">{codes.map((c) => <code key={c}>{c}</code>)}</div>
          <button className="btn plain small" onClick={() => navigator.clipboard?.writeText(codes.join('\n'))}>Copy</button>{' '}
          <button className="btn small" onClick={() => setCodes(null)}>I've saved them</button></span></div>
      )}
      {!on && !setup && <div className="form"><button className="btn" onClick={() => run(async () => setSetup(await api.post('/api/auth/2fa/start')))}>Set up two-step login</button></div>}
      {!on && setup && (
        <div className="tfa-setup">
          <div className="tfa-qr" dangerouslySetInnerHTML={{ __html: setup.qr }} />
          <div className="tfa-steps">
            <ol className="small">
              <li>On your phone, open your authenticator app and add a new code by scanning this QR code. On the iPhone you can also{' '}
                <a href={setup.uri}>tap here</a> to add it to Passwords.</li>
              <li>Can't scan? Enter this key by hand: <code className="tfa-key">{setup.secret.match(/.{1,4}/g)?.join(' ')}</code></li>
              <li>Type the 6-digit code it shows:</li>
            </ol>
            <form className="form" onSubmit={(e) => { e.preventDefault(); run(async () => {
              const r = await api.post<{ backup_codes: string[] }>('/api/auth/2fa/confirm', { code }); setCodes(r.backup_codes); setSetup(null); setCode(''); reloadAuth() }) }}>
              <input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" style={{ width: 130, letterSpacing: 3 }} />
              <button className="btn">Turn on</button><button type="button" className="btn plain" onClick={() => setSetup(null)}>Cancel</button>
            </form>
          </div>
        </div>
      )}
      {on && !asking && <div className="form">
        <button className="btn plain" onClick={() => setAsking('backup')}>New backup codes</button>
        <button className="btn plain" onClick={() => setAsking('off')}>Turn off</button></div>}
      {on && asking && (
        <form className="form" onSubmit={(e) => { e.preventDefault(); run(async () => {
          if (asking === 'off') { await api.post('/api/auth/2fa/off', { password: pw }); reloadAuth() }
          else { const r = await api.post<{ backup_codes: string[] }>('/api/auth/2fa/backup', { password: pw }); setCodes(r.backup_codes) }
          setAsking(''); setPw('') }) }}>
          <label className="field">Your password to {asking === 'off' ? 'turn it off' : 'make new codes'}
            <input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
          <button className="btn">{asking === 'off' ? 'Turn off' : 'Make new codes'}</button>
          <button type="button" className="btn plain" onClick={() => { setAsking(''); setPw('') }}>Cancel</button>
        </form>
      )}
    </section>
  )
}
