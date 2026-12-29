import { useEffect, useState } from 'react'
import { api } from '../api'
import { when } from '../format'

type Last = { swapped: Record<string, number>; amounts_disguised: boolean; at: string; model: string }
type Priv = { mode: 'cloud' | 'all' | 'off'; amounts: boolean; words: string[]; last: Last | null }
type Preview = { before: string; after: string }

const KIND: Record<string, string> = { PERSON: 'people', ACCOUNT: 'accounts', PLACE: 'your words', ENDING: 'card endings',
  NUMBER: 'long numbers', EMAIL: 'e-mails', PHONE: 'phone numbers', ADDRESS: 'addresses', IDNUMBER: 'ID numbers' }

export default function PrivacySection() {
  const [p, setP] = useState<Priv | null>(null)
  const [words, setWords] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [msg, setMsg] = useState('')
  useEffect(() => { api.get<Priv>('/api/ai/privacy').then((r) => { setP(r); setWords(r.words.join(', ')) }).catch(() => {}) }, [])
  if (!p) return null

  const save = async (patch: Partial<{ mode: string; amounts: boolean; words: string }>) => {
    const r = await api.put<Priv>('/api/ai/privacy', patch)
    setP({ ...p, ...r }); setMsg('Saved.'); setPreview(null)
  }
  const show = async () => setPreview(await api.get<Preview>('/api/ai/privacy/preview'))

  return (
    <section className="glass card">
      <h2>AI privacy filter</h2>
      <div className="small muted">Before your data goes to an AI model, Fiscally Fit swaps out names, account names, card endings,
        long numbers, e-mails, phone numbers and addresses for stand-ins like PERSON_A and ACCOUNT_2, and disguises every dollar
        amount with a secret multiplier picked fresh each time. The answer is translated back before you see it. Store names,
        categories, dates and percentages stay so the AI can still do its job. Receipt photos sent to a hosted model can't be filtered.</div>
      <div className="seg" style={{ marginTop: 10 }}>
        {([['cloud', 'Hosted model only'], ['all', 'Every model'], ['off', 'Off']] as const).map(([v, l]) => (
          <button key={v} className={p.mode === v ? 'on' : ''} onClick={() => save({ mode: v })}>{l}</button>
        ))}
      </div>
      <div className="small muted">"Hosted model only" filters requests that leave your server; your local Ollama model stays at home either way.</div>
      {p.mode !== 'off' && (
        <>
          <label className="check" style={{ marginTop: 8 }}>
            <input type="checkbox" checked={p.amounts} onChange={(e) => save({ amounts: e.target.checked })} />
            Disguise dollar amounts too</label>
          <div className="form-row">
            <label className="field" style={{ flex: 1 }}>Extra words to hide (comma separated: your town, employer, landlord…)
              <input value={words} onChange={(e) => setWords(e.target.value)} placeholder="e.g. your town, your employer" /></label>
            <button className="btn plain" onClick={() => save({ words })}>Save words</button>
          </div>
          <button className="btn plain small" style={{ alignSelf: 'flex-start' }} onClick={show}>Show what the AI sees</button>
        </>
      )}
      {preview && (
        <div className="priv-preview">
          <div><div className="small muted">You see</div><pre>{preview.before}</pre></div>
          <div><div className="small muted">The AI sees</div><pre>{preview.after}</pre></div>
        </div>
      )}
      {p.last && <div className="small muted">Last AI request ({p.last.model}, {when(p.last.at)}): swapped {
        Object.entries(p.last.swapped).map(([k, n]) => `${n} ${KIND[k] ?? k.toLowerCase()}`).join(', ') || 'nothing'}{p.last.amounts_disguised ? '; amounts disguised' : ''}.</div>}
      {msg && <div className="good small">{msg}</div>}
    </section>
  )
}
