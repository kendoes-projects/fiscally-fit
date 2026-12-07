import { useState } from 'react'
import { api } from '../../api'

/** Settings → Start fresh: erase your whole Personal history (not your login, settings or the House side). */

interface Summary { transactions: number; values: number; contributions: number; receipts: number
  accounts: number; unconnected_accounts: number; connected_accounts: number }

export function StartFreshSection() {
  const [s, setS] = useState<Summary | null>(null)
  const [opts, setOpts] = useState({ remove_accounts: false, receipts: false, redownload: true })
  const [typed, setTyped] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const look = () => { setError(''); setMsg(''); api.get<Summary>('/api/me/history').then(setS).catch((e) => setError(e.message)) }
  const erase = async () => {
    setBusy(true); setError('')
    try {
      const r = await api.post<Summary & { accounts_removed: number; receipts_removed: number }>('/api/me/history/erase', { ...opts, confirm: typed, password })
      setMsg(`Erased ${r.transactions} transactions, ${r.values} account values and ${r.contributions} contributions` +
        `${r.receipts_removed ? `, ${r.receipts_removed} receipts` : ''}${r.accounts_removed ? ` and ${r.accounts_removed} accounts` : ''}.` +
        (opts.redownload && r.connected_accounts ? ' Press "Sync now" (or wait for tomorrow morning) to download recent history from your bank again.' : ''))
      setS(null); setTyped(''); setPassword('')
    } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }
  return (
    <section className="glass card danger-zone" data-keywords="erase delete wipe reset clear history start over fresh">
      <h2>Start fresh</h2>
      <div className="small muted">Erase the history on your Personal side to start over: every transaction (from your bank, CSV imports
        and ones you added), account balances and investment history. Your login, settings, categories, rules, budgets, goals, bank
        connections and the shared House side stay. Nobody else's data is touched. This can't be undone, so make a backup first.</div>
      {!s && <div className="form"><button className="btn plain" onClick={look}>See what would be erased…</button></div>}
      {s && <>
        <ul className="small fresh-list">
          <li><b>{s.transactions}</b> transactions</li>
          <li><b>{s.values}</b> recorded account values and <b>{s.contributions}</b> investment contributions</li>
          <li><b>{s.accounts}</b> accounts stay ({s.connected_accounts} connected to a bank) unless you choose below</li>
        </ul>
        <label className="check small"><input type="checkbox" checked={opts.remove_accounts} onChange={(e) => setOpts({ ...opts, remove_accounts: e.target.checked })} />
          Also remove the {s.unconnected_accounts} account{s.unconnected_accounts === 1 ? '' : 's'} that aren't connected to a bank</label>
        <label className="check small"><input type="checkbox" checked={opts.receipts} onChange={(e) => setOpts({ ...opts, receipts: e.target.checked })} />
          Also delete my {s.receipts} receipt{s.receipts === 1 ? '' : 's'} (otherwise they stay, unlinked)</label>
        <label className="check small"><input type="checkbox" checked={opts.redownload} onChange={(e) => setOpts({ ...opts, redownload: e.target.checked })} />
          Download recent history from my bank again at the next sync</label>
        <div className="form">
          <label className="small">Type ERASE<input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="ERASE" autoComplete="off" /></label>
          <label className="small">Your password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
          <button className="btn danger-solid" onClick={erase} disabled={busy || typed !== 'ERASE' || !password}>{busy ? 'Erasing…' : 'Erase my history'}</button>
          <button className="btn plain" onClick={() => { setS(null); setTyped(''); setPassword('') }}>Cancel</button>
        </div>
      </>}
      {msg && <div className="small pos">{msg}</div>}
      {error && <div className="error small">{error}</div>}
    </section>
  )
}
