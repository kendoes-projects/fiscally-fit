import { useEffect, useState } from 'react'
import { api, NotifySettings } from '../../api'
import { useApp } from '../../App'

export const HOURS = Array.from({ length: 24 }, (_, h) => [h, new Date(2000, 0, 1, h).toLocaleTimeString('en-US', { hour: 'numeric' })] as const)

export function NotifySection() {
  const { me } = useApp()
  const [s, setS] = useState<NotifySettings | null>(null)
  const [token, setToken] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { api.get<NotifySettings>('/api/notify/settings').then(setS) }, [])
  if (!s) return null
  const save = async (extra: Partial<NotifySettings> = {}) => {
    setError(''); setMsg('')
    try {
      const body: Record<string, unknown> = { ...s, ...extra }
      delete body.ntfy_token_set
      if (token) body.ntfy_token = token
      setS(await api.put<NotifySettings>('/api/notify/settings', body))
      setToken('')
      setMsg('Saved.')
    } catch (e) { setError((e as Error).message) }
  }
  const test = async () => {
    setError(''); setMsg('')
    try { await save(); await api.post('/api/notify/test'); setMsg('Sent a test notification. Check your phone.') } catch (e) { setError((e as Error).message) }
  }
  const digest = async () => {
    const r = await api.post<{ lines: string[]; pushed: boolean }>('/api/notify/digest-now')
    setMsg((r.pushed ? 'Sent: ' : 'Would send: ') + (r.lines.join(' · ') || 'nothing needs attention today'))
  }
  const toggle = (k: keyof NotifySettings) => (
    <label className="small" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
      <input type="checkbox" checked={Boolean(s[k])} onChange={(e) => setS({ ...s, [k]: e.target.checked })} style={{ minHeight: 0 }} />
    </label>
  )
  return (
    <section className="glass card">
      <h2>Phone notifications</h2>
      <div className="small muted">Uses <a href="https://ntfy.sh" target="_blank" rel="noreferrer">ntfy</a>: install the ntfy app on your phone, subscribe to a topic name only you know, and enter it here.
        You can use the free ntfy.sh server or run ntfy yourself on Unraid. Everything is also kept in the app's Notifications page.</div>
      <div className="form">
        <label className="field">ntfy server<input value={s.ntfy_url} onChange={(e) => setS({ ...s, ntfy_url: e.target.value })} style={{ width: 220 }} /></label>
        <label className="field">Topic<input value={s.ntfy_topic} onChange={(e) => setS({ ...s, ntfy_topic: e.target.value })} placeholder="e.g. ledger-k7f2q9" /></label>
        <label className="field">Access token (optional){s.ntfy_token_set ? ' · saved' : ''}<input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder={s.ntfy_token_set ? '••••••' : ''} /></label>
        {me.is_admin && <label className="field">App address (for tapping a notification)<input value={s.app_url} onChange={(e) => setS({ ...s, app_url: e.target.value })} style={{ width: 240 }} /></label>}
      </div>
      <div className="notify-grid">
        <label>{toggle('notify_digest')} Daily summary at
          <select value={s.digest_hour} onChange={(e) => setS({ ...s, digest_hour: Number(e.target.value) })}>{HOURS.map(([h, l]) => <option key={h} value={h}>{l}</option>)}</select>
          <span className="muted small">upkeep due, shopping list, bills due soon, receipts waiting, expiring warranties</span></label>
        <label>{toggle('notify_receipts')} Ask for receipts on purchases over $
          <input type="number" min={0} value={s.receipt_min} onChange={(e) => setS({ ...s, receipt_min: Number(e.target.value) })} style={{ width: 80 }} />
          <span className="muted small">in these categories:</span>
          <input value={s.receipt_categories} onChange={(e) => setS({ ...s, receipt_categories: e.target.value })} style={{ flex: 1, minWidth: 260 }} /></label>
        <label>{toggle('notify_large')} Charges over $
          <input type="number" min={0} value={s.large_charge} onChange={(e) => setS({ ...s, large_charge: Number(e.target.value) })} style={{ width: 90 }} /></label>
        {me.house_access && <label>{toggle('notify_settle')} House settle-up on the 1st of each month</label>}
        <label>{toggle('notify_budget')} Budgets: getting close, on pace to go over, and over</label>
        <label>{toggle('notify_anomaly')} Unusual charges: double charges, much more than usual at a store, a bill that went up</label>
        <label>{toggle('notify_wrap')} Weekly wrap-up on
          <select value={s.wrap_day} onChange={(e) => setS({ ...s, wrap_day: Number(e.target.value) })}>
            {['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
          at <select value={s.wrap_hour} onChange={(e) => setS({ ...s, wrap_hour: Number(e.target.value) })}>{HOURS.map(([h, l]) => <option key={h} value={h}>{l}</option>)}</select></label>
        <label>{toggle('notify_sync')} When the bank sync fails</label>
        {me.is_admin && <label><span style={{ width: 24 }} /> Read everyone's receipts overnight at
          <select value={s.receipt_hour} onChange={(e) => setS({ ...s, receipt_hour: Number(e.target.value) })}>{HOURS.map(([h, l]) => <option key={h} value={h}>{l}</option>)}</select></label>}
      </div>
      <div className="form">
        <button className="btn" onClick={() => save({ notify_enabled: true })}>{s.notify_enabled ? 'Save' : 'Turn on'}</button>
        <button className="btn plain" onClick={test}>Send a test</button>
        <button className="btn plain" onClick={digest}>Preview today's summary</button>
        {s.notify_enabled && <button className="btn plain" onClick={() => save({ notify_enabled: false })}>Turn off</button>}
        <span className="small muted">{s.notify_enabled ? 'On' : 'Off'}</span>
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </section>
  )
}
