import { FormEvent, useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { money } from '../format'

type PAccount = { id: number; name: string; type: string; book: string | null; hidden: boolean; balance: number
  simplefin_twin: { id: number; name: string } | null }
type PItem = { id: number; institution: string; status: string; error: string | null; last_sync: string | null; accounts: PAccount[] }
type PStatus = { configured: boolean; client_id: string; secret_saved: boolean; env: string; items_created: number
  trial_limit: number; key_error: boolean; items: PItem[] }
type SyncResult = { ok: boolean; error?: string; needs_login?: boolean; counts?: Record<string, number> }

declare global {
  interface Window {
    Plaid?: { create: (o: {
      token: string
      onSuccess: (publicToken: string, meta: { institution?: { institution_id: string; name: string } | null }) => void
      onExit: (err: { display_message?: string; error_message?: string } | null) => void
    }) => { open: () => void; destroy: () => void } }
  }
}

let loading: Promise<void> | null = null
function loadPlaid(): Promise<void> {
  if (window.Plaid) return Promise.resolve()
  if (!loading) {
    loading = new Promise((ok, fail) => {
      const s = document.createElement('script')
      s.src = 'https://cdn.plaid.com/link/v2/stable/link-initialize.js'
      s.onload = () => ok()
      s.onerror = () => { loading = null; fail(new Error("Couldn't load Plaid Link (blocked by an ad blocker or no internet?)")) }
      document.head.appendChild(s)
    })
  }
  return loading
}

/** Open Plaid Link. Resolves with the public token, or null if they closed it. */
async function openLink(token: string): Promise<{ publicToken: string; institution: { institution_id: string; name: string } | null } | null> {
  await loadPlaid()
  return new Promise((resolve, reject) => {
    const h = window.Plaid!.create({
      token,
      onSuccess: (publicToken, meta) => { h.destroy(); resolve({ publicToken, institution: meta.institution ?? null }) },
      onExit: (err) => { h.destroy(); err ? reject(new Error(err.display_message || err.error_message || 'Plaid Link closed with an error')) : resolve(null) },
    })
    h.open()
  })
}

const counts = (r: SyncResult) => r.ok
  ? `${r.counts?.new ?? 0} new, ${r.counts?.updated ?? 0} updated${r.counts?.removed ? `, ${r.counts.removed} removed` : ''}.`
  : r.needs_login ? 'The bank needs you to log in again.' : `Sync failed: ${r.error}`

export default function PlaidSection() {
  const { me, reloadSync } = useApp()
  const [st, setSt] = useState<PStatus | null>(null)
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [editKeys, setEditKeys] = useState(false)
  const load = () => api.get<PStatus>('/api/plaid').then(setSt).catch((e) => setError((e as Error).message))
  useEffect(() => { load() }, [])

  const run = async (label: string, f: () => Promise<void>) => {
    setBusy(label); setError(''); setMsg('')
    try { await f() } catch (e) { setError((e as Error).message) } finally { setBusy(''); load(); reloadSync() }
  }
  const connect = () => run('connect', async () => {
    const { link_token } = await api.post<{ link_token: string }>('/api/plaid/link-token')
    const got = await openLink(link_token)
    if (!got) return
    setMsg('Connected. Pulling up to two years of history — this can take a minute…')
    const r = await api.post<{ sync: SyncResult }>('/api/plaid/exchange', { public_token: got.publicToken, institution: got.institution })
    setMsg(r.sync.ok
      ? `Connected ${got.institution?.name ?? 'the bank'}: ${r.sync.counts?.new_accounts ?? 0} accounts, ${r.sync.counts?.new ?? 0} transactions. Plaid sometimes needs a few minutes to gather older history; it comes in on the next sync. Assign new accounts on the Accounts page.`
      : `Connected, but the first sync failed: ${r.sync.error}`)
  })
  const relogin = (it: PItem) => run('relogin' + it.id, async () => {
    const { link_token } = await api.post<{ link_token: string }>(`/api/plaid/link-token?item_id=${it.id}`)
    if (!(await openLink(link_token))) return
    setMsg(`${it.institution}: ` + counts(await api.post<SyncResult>(`/api/plaid/items/${it.id}/reconnected`)))
  })
  const syncOne = (it: PItem) => run('sync' + it.id, async () => {
    setMsg(`${it.institution}: ` + counts(await api.post<SyncResult>(`/api/plaid/items/${it.id}/sync`)))
  })
  const remove = (it: PItem) => {
    if (!confirm(`Disconnect ${it.institution} from Plaid? Its accounts and history stay in Fiscally Fit. On Plaid's free plan this does NOT give the connection slot back.`)) return
    run('rm' + it.id, async () => { await api.del(`/api/plaid/items/${it.id}`); setMsg(`${it.institution} disconnected.`) })
  }
  const switchOver = (a: PAccount) => {
    if (!a.simplefin_twin) return
    if (!confirm(`Use Plaid for "${a.name}" from now on? Its history from "${a.simplefin_twin.name}" moves over (your categories and notes stay), and the SimpleFIN copy is hidden.`)) return
    run('sw' + a.id, async () => {
      const r = await api.post<{ matched: number; moved: number }>(`/api/plaid/switch?plaid_account=${a.id}&simplefin_account=${a.simplefin_twin!.id}`)
      setMsg(`Switched: ${r.matched} matching charges merged, ${r.moved} older ones moved over.`)
    })
  }

  if (!st) return null
  const left = st.trial_limit - st.items_created
  return (
    <section className="glass card">
      <h2>Plaid</h2>
      <div className="small muted">A second way to bring in banks — useful for ones SimpleFIN struggles with. It also fills in card APRs,
        minimum payments and loan details when the bank shares them. Accounts you already get through SimpleFIN start hidden so nothing counts twice.</div>

      {(!st.configured || editKeys) && (me.is_admin
        ? <PlaidKeys st={st} onSaved={(m, ok) => { ok ? setMsg(m) : setError(m); setEditKeys(false); load() }} />
        : <div className="small">An admin needs to add the Plaid keys first.</div>)}
      {st.key_error && <div className="error">The saved Plaid secret can't be read (APP_SECRET changed?). Enter it again.</div>}

      {st.configured && !editKeys && (
        <>
          {st.items.map((it) => (
            <div key={it.id} className="plaid-item">
              <div className="row-between">
                <div>
                  <b>{it.institution}</b>{' '}
                  {it.status === 'ok' && <span className="small muted">{it.last_sync ? `synced ${new Date(it.last_sync + 'Z').toLocaleString()}` : 'not synced yet'}</span>}
                  {it.status === 'needs_login' && <span className="small up">needs you to log in again</span>}
                  {it.status === 'error' && <span className="small up">last sync failed</span>}
                </div>
                <div className="form" style={{ margin: 0 }}>
                  {it.status === 'needs_login'
                    ? <button className="btn" disabled={!!busy} onClick={() => relogin(it)}>{busy === 'relogin' + it.id ? 'Opening…' : 'Log in again'}</button>
                    : <button className="btn plain" disabled={!!busy} onClick={() => syncOne(it)}>{busy === 'sync' + it.id ? 'Syncing…' : 'Sync'}</button>}
                  <button className="btn danger" disabled={!!busy} onClick={() => remove(it)}>Disconnect</button>
                </div>
              </div>
              {it.error && it.status !== 'ok' && <div className="small muted">{it.error}</div>}
              {it.accounts.map((a) => (
                <div key={a.id} className="small row-between" style={{ paddingLeft: 12 }}>
                  <span>{a.name} <span className="muted">· {a.type}{a.hidden ? ' · hidden' : a.book ? ` · ${a.book}` : ' · not assigned yet'}</span></span>
                  <span>
                    {money(a.balance)}
                    {a.hidden && a.simplefin_twin && <> · <button className="linkbtn" disabled={!!busy} onClick={() => switchOver(a)}>
                      Also in SimpleFIN as "{a.simplefin_twin.name}" — switch to Plaid</button></>}
                  </span>
                </div>
              ))}
            </div>
          ))}
          <div className="form">
            <button className="btn" disabled={!!busy || (st.env === 'production' && left <= 0)} onClick={connect}>
              {busy === 'connect' ? 'Working…' : 'Connect a bank with Plaid'}</button>
            {me.is_admin && <button className="btn plain" onClick={() => setEditKeys(true)}>Plaid keys</button>}
          </div>
          {st.env === 'production' && <div className="small muted">
            {left > 0 ? `${left} of ${st.trial_limit} free connections left on Plaid's Trial plan (removing one doesn't free a slot).`
              : `All ${st.trial_limit} free connections are used.`} Connect from a computer's browser: some banks (Chase, Capital One…)
            open their own login in a popup, which needs a secure address to work on phones.</div>}
          {st.env === 'sandbox' && <div className="small muted">Sandbox: test banks only. Log in with user_good / pass_good.</div>}
        </>
      )}
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </section>
  )
}

function PlaidKeys({ st, onSaved }: { st: PStatus; onSaved: (msg: string, ok: boolean) => void }) {
  const [clientId, setClientId] = useState(st.client_id)
  const [secret, setSecret] = useState('')
  const [env, setEnv] = useState(st.env)
  const [busy, setBusy] = useState(false)
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true)
    try {
      const r = await api.put<{ ok: boolean; message: string }>('/api/plaid/settings', { client_id: clientId, secret: secret || null, env })
      onSaved(r.ok ? 'Plaid keys saved and working.' : `Saved, but Plaid said: ${r.message}`, r.ok)
    } catch (err) { onSaved((err as Error).message, false) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={save} style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 10 }}>
      <div className="small muted">At dashboard.plaid.com → Developers → Keys, copy the client ID and the secret for the environment you pick.
        The secret is stored encrypted and never shown again.</div>
      <div className="form-row">
        <label className="field">Client ID<input value={clientId} onChange={(e) => setClientId(e.target.value)} required /></label>
        <label className="field">Secret<input type="password" value={secret} onChange={(e) => setSecret(e.target.value)}
          placeholder={st.secret_saved ? 'saved — leave blank to keep' : ''} required={!st.secret_saved} /></label>
        <label className="field">Environment<select value={env} onChange={(e) => setEnv(e.target.value)}>
          <option value="production">Production (real banks)</option><option value="sandbox">Sandbox (test banks)</option></select></label>
      </div>
      <button className="btn" disabled={busy} style={{ alignSelf: 'flex-start' }}>{busy ? 'Checking…' : 'Save and test'}</button>
    </form>
  )
}
