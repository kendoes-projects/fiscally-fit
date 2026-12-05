import { useEffect, useState } from 'react'
import { api } from '../../api'
import { useApp } from '../../App'

export function AISection() {
  const { ai, reloadAI } = useApp()
  const [url, setUrl] = useState(ai?.url ?? 'http://localhost:11434')
  const [models, setModels] = useState<string[]>([])
  const [model, setModel] = useState(ai?.model ?? '')
  const [vision, setVision] = useState('')
  useEffect(() => { api.get<{ vision_model: string }>('/api/receipts').then((r) => setVision(r.vision_model)).catch(() => {}) }, [])
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const test = async () => {
    setBusy(true); setError(''); setMsg('')
    try {
      const r = await api.post<{ models: string[] }>('/api/ai/models', { url })
      setModels(r.models)
      if (!model && r.models[0]) setModel(r.models[0])
      setMsg(r.models.length ? `Connected. Found ${r.models.length} model${r.models.length > 1 ? 's' : ''}.` : 'Connected, but no models are pulled yet.')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const save = async (enabled: boolean) => {
    setError('')
    try {
      await api.put('/api/ai/settings', { url, model, enabled })
      await api.put('/api/receipts/vision-model', { model: vision })
      reloadAI()
      setMsg(enabled ? `Local AI is on, using ${model}.` : 'Local AI is off.')
    } catch (e) { setError((e as Error).message) }
  }

  return (
    <section className="glass card">
      <h2>Local AI (Ollama)</h2>
      <div className="small muted">Optional. Suggests categories, answers questions about your totals and writes a month-in-review.
        It runs on your own Ollama, so your data stays on your server. It never changes anything until you click.
        A small model (3–4B, like qwen2.5:3b or llama3.2:3b) is plenty and fits next to your other GPU apps.</div>
      <div className="form">
        <label className="field">Ollama address<input value={url} onChange={(e) => setUrl(e.target.value)} style={{ width: 280 }} /></label>
        <button className="btn plain" onClick={test} disabled={busy}>{busy ? 'Checking…' : 'Test & list models'}</button>
        <label className="field">Model
          {models.length ? (
            <select value={model} onChange={(e) => setModel(e.target.value)}>{models.map((m) => <option key={m}>{m}</option>)}</select>
          ) : <input value={model} onChange={(e) => setModel(e.target.value)} placeholder="e.g. qwen2.5:3b" />}
        </label>
      </div>
      <div className="form">
        <label className="field">Vision model for receipts
          {models.length ? (
            <select value={vision} onChange={(e) => setVision(e.target.value)}><option value="">(none)</option>{models.map((m) => <option key={m}>{m}</option>)}</select>
          ) : <input value={vision} onChange={(e) => setVision(e.target.value)} placeholder="e.g. qwen2.5vl:3b" />}
        </label>
        <span className="small muted" style={{ maxWidth: 420 }}>Reads receipt photos overnight. Needs a model that understands images, like qwen2.5vl:3b, gemma3:4b or llava:7b (pull it in Ollama first).</span>
      </div>
      <div className="form">
        <button className="btn" onClick={() => save(true)} disabled={!model}>{ai?.enabled ? 'Save' : 'Turn on'}</button>
        {ai?.enabled && <button className="btn plain" onClick={() => save(false)}>Turn off</button>}
        <span className="small muted">{ai?.enabled ? `On · ${ai.model}` : 'Off'}</span>
      </div>
      {msg && <div className="good small">{msg}</div>}
      {error && <div className="error">{error}</div>}
    </section>
  )
}
