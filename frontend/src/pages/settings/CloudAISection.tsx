import { useEffect, useState } from 'react'
import { api } from '../../api'
import { useApp } from '../../App'

export function AIStatus() {
  const { ai } = useApp()
  return (
    <section className="glass card">
      <h2>Local AI</h2>
      <div className="small muted">{ai?.enabled ? `On, using ${ai.model}. The admin manages this.` : 'Off. The admin can turn it on.'}</div>
    </section>
  )
}

export interface CloudCfg {
  provider: string; base_url: string; model: string; key_set: boolean; key_hint: string; key_error?: string; ready: boolean
  routes: Record<string, 'local' | 'cloud'>; features: Record<string, string>
  providers: Record<string, { name: string; base_url: string }>
}

export const PRIVACY: Record<string, string> = {
  categorize: 'sends payee names, amounts and dates of the transactions being sorted',
  ask: 'sends your monthly and yearly totals by category',
  review: "sends this month's totals by category",
  receipts: 'sends the receipt photo',
}

export const MODEL_HINT: Record<string, string> = { anthropic: 'e.g. claude-sonnet-5-5', openai: 'pick from the list', compatible: 'model name from your provider' }

export function CloudAISection() {
  const { reloadAI } = useApp()
  const [cfg, setCfg] = useState<CloudCfg | null>(null)
  const [f, setF] = useState({ provider: '', base_url: '', model: '', key: '' })
  const [routes, setRoutes] = useState<Record<string, 'local' | 'cloud'>>({})
  const [models, setModels] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')

  useEffect(() => {
    api.get<CloudCfg>('/api/ai/cloud').then((c) => {
      setCfg(c); setRoutes(c.routes); setF({ provider: c.provider || 'anthropic', base_url: c.base_url, model: c.model, key: '' })
    }).catch(() => {})
  }, [])
  if (!cfg) return null

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what); setError(''); setMsg('')
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  const body = (extra: object = {}) => ({ provider: f.provider, base_url: f.base_url, model: f.model, ...(f.key ? { api_key: f.key } : {}), ...extra })
  const list = () => run('list', async () => {
    const r = await api.post<{ models: string[] }>('/api/ai/cloud/models', body())
    if (f.key) {  // the key worked, so keep it
      const c = await api.put<CloudCfg>('/api/ai/cloud', body({ routes }))
      setCfg(c); setF((x) => ({ ...x, key: '' })); reloadAI()
    }
    setModels(r.models)
    if (!f.model && r.models[0]) setF({ ...f, model: r.models[0] })
    setMsg(`Key works. ${r.models.length} models available.`)
  })
  const save = (extra: object = {}) => run('save', async () => {
    const c = await api.put<CloudCfg>('/api/ai/cloud', body({ routes, ...extra }))
    setCfg(c); setF({ ...f, key: '' }); reloadAI()
    setMsg(c.ready ? 'Saved.' : 'Saved. Add a key and a model to use it.')
  })
  const test = () => run('test', async () => {
    await api.put<CloudCfg>('/api/ai/cloud', body({ routes }))
    const r = await api.post<{ reply: string; seconds: number; model: string }>('/api/ai/cloud/test', {})
    setMsg(`${r.model} answered "${r.reply}" in ${r.seconds}s.`); setF({ ...f, key: '' })
    setCfg(await api.get<CloudCfg>('/api/ai/cloud')); reloadAI()
  })
  const removeKey = () => run('save', async () => {
    const all = Object.fromEntries(Object.keys(cfg.features).map((k) => [k, 'local'])) as Record<string, 'local'>
    const c = await api.put<CloudCfg>('/api/ai/cloud', { api_key: '', routes: all })
    setCfg(c); setRoutes(c.routes); reloadAI(); setMsg('Key removed. Everything uses local AI again.')
  })

  return (
    <section className="glass card">
      <h2>Your bigger model (optional)</h2>
      {cfg.key_error && <div className="glass banner warn small"><span>{cfg.key_error}</span></div>}
      <div className="small muted">Local AI stays the default. Add your own API key to use a larger hosted model, then choose which features use it.
        This setup is yours alone: other people on Fiscally Fit add their own key, and each person's usage is billed to their own API account.
        Anything set to "Bigger model" sends the data listed below to that provider.</div>
      <div className="form">
        <label className="field">Provider
          <select value={f.provider} onChange={(e) => { setF({ ...f, provider: e.target.value, model: '' }); setModels([]) }}>
            {Object.entries(cfg.providers).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
          </select></label>
        {f.provider === 'compatible' && (
          <label className="field">API address<input value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })}
            placeholder="https://openrouter.ai/api/v1" style={{ width: 280 }} /></label>
        )}
        <label className="field">API key
          <input type="password" autoComplete="off" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })}
            placeholder={cfg.key_set ? `saved (${cfg.key_hint}) · type to replace` : 'paste your key'} style={{ width: 260 }} />
          {cfg.key_set && !f.key && <span className="small good">✓ Key saved ({cfg.key_hint})</span>}
          {f.key && <span className="small up">Not saved yet: press Save or Check key</span>}</label>
        <button className="btn plain" onClick={list} disabled={!!busy || (!f.key && !cfg.key_set)}>{busy === 'list' ? 'Checking…' : 'Check key & list models'}</button>
      </div>
      <div className="form">
        <label className="field">Model
          {models.length ? (
            <select value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })}>
              {!models.includes(f.model) && f.model && <option>{f.model}</option>}
              {models.map((m) => <option key={m}>{m}</option>)}
            </select>
          ) : <input value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} placeholder={MODEL_HINT[f.provider]} style={{ width: 240 }} />}
        </label>
        <button className="btn plain" onClick={test} disabled={!!busy || !f.model || (!f.key && !cfg.key_set)}>{busy === 'test' ? 'Testing…' : 'Send a test message'}</button>
      </div>

      <div className="scroll"><table>
        <thead><tr><th>Feature</th><th>Uses</th><th>What a bigger model would see</th></tr></thead>
        <tbody>{Object.entries(cfg.features).map(([k, label]) => (
          <tr key={k}>
            <td>{label}</td>
            <td><div className="seg" role="group" aria-label={`${label}: which model`}>
              <button type="button" className={routes[k] !== 'cloud' ? 'on' : ''} onClick={() => setRoutes({ ...routes, [k]: 'local' })}>Local</button>
              <button type="button" className={routes[k] === 'cloud' ? 'on' : ''} onClick={() => setRoutes({ ...routes, [k]: 'cloud' })}>Bigger model</button>
            </div></td>
            <td className="small muted" style={{ whiteSpace: 'normal' }}>{PRIVACY[k]}</td>
          </tr>
        ))}</tbody>
      </table></div>
      <div className="small muted">On the Ask page you can switch to the bigger model for a single question, and on Review and Transactions
        the <b>Smart sort</b> button runs it once over your uncategorized transactions. It never runs by itself.</div>
      <div className="form">
        <button className="btn" onClick={() => save()} disabled={!!busy}>{busy === 'save' ? 'Saving…' : 'Save'}</button>
        {cfg.key_set && <button className="btn danger" onClick={removeKey} disabled={!!busy}>Remove key</button>}
        <span className="small muted">{cfg.ready ? `Ready · ${cfg.model}` : 'Not set up'}</span>
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </section>
  )
}
