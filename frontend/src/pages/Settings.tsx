import { FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { themeClass, useApp } from '../App'
import { when } from '../format'
import PlaidSection from '../components/PlaidSection'
import PrivacySection from '../components/PrivacySection'
import SecuritySection from '../components/SecuritySection'
import JobsSection from '../components/JobsSection'
import { AISection } from './settings/AISection'
import { NotifySection } from './settings/NotifySection'
import { ShareSection } from './settings/ShareSection'
import { AccountSection } from './settings/AccountSection'
import { AIStatus, CloudAISection } from './settings/CloudAISection'
import { TwoStepSection } from './settings/TwoStepSection'
import { AwaySection } from './settings/AwaySection'
import { startTour } from '../components/Tour'
import { StartFreshSection } from './settings/StartFresh'

const SOURCE_URL = 'https://github.com/kendoes-projects/fiscally-fit'

export default function Settings() {
  const { sync, reloadSync, me } = useApp()
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [theme, setTheme] = useState(localStorage.getItem('ledger.theme') || 'dark')

  const connect = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError(''); setMsg('')
    try {
      const r = await api.post<{ sync: { ok: boolean; error?: string; counts?: Record<string, number> } }>('/api/simplefin/connect', { token })
      setToken('')
      setMsg(r.sync.ok ? `Connected. Pulled ${r.sync.counts?.accounts ?? 0} accounts and ${r.sync.counts?.new ?? 0} transactions. Assign the accounts on the Accounts page.`
        : `Connected, but the first sync failed: ${r.sync.error}`)
      reloadSync()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  const syncNow = async () => {
    setBusy(true); setError(''); setMsg('')
    try {
      const r = await api.post<{ counts: Record<string, number>; errors: string[] }>('/api/sync')
      setMsg(`Synced: ${r.counts.new} new, ${r.counts.updated} updated.${r.errors.length ? ' Notes: ' + r.errors.join('; ') : ''}`)
      reloadSync()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  const disconnect = async () => {
    if (!confirm('Disconnect SimpleFIN? Your saved transactions stay.')) return
    await api.post('/api/simplefin/disconnect')
    reloadSync()
  }
  const page = useRef<HTMLDivElement>(null)
  useEffect(() => {  // phones: tap a section's title to open or fold it
    const root = page.current
    if (!root) return
    const onClick = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      const sec = t.closest('.card') as HTMLElement | null
      if (!sec || sec.parentElement !== root || !window.matchMedia('(max-width: 820px)').matches) return
      const head = sec.firstElementChild
      if (!head || !head.contains(t) || t.closest('button, a, input, select, label')) return
      if (sec.classList.contains('first')) return
      sec.classList.toggle('unfolded')
    }
    root.addEventListener('click', onClick)
    return () => root.removeEventListener('click', onClick)
  }, [])
  // search: hide the sections that don't mention what you typed (and open the matching ones on phones)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<number | null>(null)
  useEffect(() => {
    const root = page.current
    if (!root) return
    const apply = () => {
      const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
      let n = 0
      root.querySelectorAll<HTMLElement>(':scope > .card').forEach((sec) => {
        const text = (sec.textContent + ' ' + (sec.dataset.keywords ?? '') + ' ' +
          Array.from(sec.querySelectorAll('input, textarea')).map((el) => (el as HTMLInputElement).placeholder).join(' ')).toLowerCase()
        const match = !words.length || words.every((w) => text.includes(w))
        sec.classList.toggle('search-miss', !match)
        if (words.length && match) { sec.classList.add('unfolded'); sec.dataset.searchOpened = '1'; n++ }
        if (!words.length && sec.dataset.searchOpened) { sec.classList.remove('unfolded'); delete sec.dataset.searchOpened }
      })
      setHits(words.length ? n : null)
    }
    apply()
    if (!q.trim()) return
    const mo = new MutationObserver(() => { mo.disconnect(); apply(); mo.observe(root, { childList: true, subtree: true }) })
    mo.observe(root, { childList: true, subtree: true })
    return () => mo.disconnect()
  }, [q])
  const pickTheme = (t: string) => {
    localStorage.setItem('ledger.theme', t)
    document.documentElement.className = themeClass(t)
    setTheme(t)
  }

  return (
    <div className="settings-page" ref={page}>
      <h1>Settings</h1>
      <div className="settings-search">
        <span className="ico" aria-hidden="true">⌕</span>
        <input type="search" placeholder="Search settings: bank, AI, PIN, theme, notifications…" value={q}
          onChange={(e) => setQ(e.target.value)} aria-label="Search settings" />
      </div>
      {hits === 0 && <div className="glass settings-none small muted">Nothing in Settings matches "{q}". Try a shorter word, like "bank" or "alert".</div>}
      <section className="glass card first" data-keywords="bank connect sync accounts token">
        <h2>SimpleFIN</h2>
        {sync?.connected ? (
          <>
            <div className="small">Connected. Syncs every day at {sync.sync_time}.
              {sync.last_sync_at && <> Last sync {when(sync.last_sync_at)}.</>}</div>
            {sync.last_status && !sync.last_status.ok && <div className="error">Last sync failed: {sync.last_status.error}</div>}
            {sync.last_status?.errors && sync.last_status.errors.length > 0 && <div className="small up">SimpleFIN reported: {sync.last_status.errors.join('; ')}</div>}
            <div className="form">
              <button className="btn" onClick={syncNow} disabled={busy}>{busy ? 'Syncing…' : 'Sync now'}</button>
              <button className="btn danger" onClick={disconnect}>Disconnect</button>
            </div>
          </>
        ) : (
          <form onSubmit={connect} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="small muted">In SimpleFIN Bridge, connect your banks, then create a setup token and paste it here. Each token works once.</div>
            <label className="field">Setup token<textarea rows={3} value={token} onChange={(e) => setToken(e.target.value)} required /></label>
            <button className="btn" disabled={busy} style={{ alignSelf: 'flex-start' }}>{busy ? 'Connecting…' : 'Connect'}</button>
          </form>
        )}
        {msg && <div className="good small">{msg}</div>}
        {error && <div className="error">{error}</div>}
      </section>
      <PlaidSection />
      <AccountSection />
      <SecuritySection />
      {me.is_admin && <JobsSection />}
      <TwoStepSection />
      <AwaySection />
      <NotifySection />
      {me.is_admin ? <AISection /> : <AIStatus />}
      <CloudAISection />
      <PrivacySection />
      {me.house_access && <ShareSection />}
      <section className="glass card">
        <h2>Appearance</h2>
        <div className="seg">
          {[['dark', 'Dark'], ['dusk', 'Dusk'], ['light', 'Light'], ['horizon', 'Horizon'], ['citrus', 'Citrus'], ['auto', 'Match device']].map(([v, l]) => (
            <button key={v} className={theme === v ? 'on' : ''} onClick={() => pickTheme(v)}>{l}</button>
          ))}
        </div>
      </section>
      <StartFreshSection />
      <section className="glass card" data-keywords="help tour onboarding version license">
        <h2>About</h2>
        <div className="small muted">Fiscally Fit {__APP_VERSION__} · free software under the GNU AGPL-3.0.{' '}
          <a href={SOURCE_URL} target="_blank" rel="noreferrer">Source code</a> ·{' '}
          <a href={SOURCE_URL + '/issues'} target="_blank" rel="noreferrer">Report a problem</a></div>
        <div className="form"><button className="btn plain" onClick={startTour}>Replay the welcome tour</button></div>
      </section>
    </div>
  )
}
