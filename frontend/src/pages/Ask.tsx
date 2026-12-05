import { FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import { aiModelFor, api } from '../api'
import { useApp } from '../App'

const EXAMPLES: Record<string, string[]> = {
  personal: ['How much did I spend on dining this year?', 'Which month did I spend the most?', 'How does this month compare with last month?'],
  house: ['How much did we spend on the cats this year?', 'Why was October cheaper?', 'What was the highest electric bill?'],
}

export default function Ask() {
  const { book, ai } = useApp()
  const [q, setQ] = useState('')
  const [history, setHistory] = useState<{ q: string; a: string; by: string }[]>([])
  const both = !!(ai?.enabled && ai.model && ai.cloud?.ready)
  const [big, setBig] = useState(ai?.cloud?.routes?.ask === 'cloud')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const ask = async (question: string) => {
    if (!question.trim()) return
    setBusy(true); setError('')
    try {
      const use = both ? (big ? 'cloud' : 'local') : undefined
      const r = await api.post<{ answer: string }>('/api/ai/ask', { book, question, use })
      const by = both ? (big ? ai!.cloud.model : ai!.model) : aiModelFor(ai, 'ask')
      setHistory((h) => [{ q: question, a: r.answer, by }, ...h])
      setQ('')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); ask(q) }

  if (!ai?.ready?.ask && !both) {
    return <section className="glass card"><h2>Ask about your money</h2>
      <div className="muted">Turn on local AI (or add a bigger model) in <Link to="/settings">Settings</Link> first.</div></section>
  }
  const using = both ? (big ? ai.cloud.model : ai.model) : aiModelFor(ai, 'ask')
  const hosted = both ? big : ai.cloud?.routes?.ask === 'cloud'
  return (
    <>
      <h1>Ask</h1>
      <div className="small muted">Answers come from your {book === 'house' ? 'House' : 'Personal'} totals, worked out by the app, and written up by {using}
        {hosted ? ' (hosted: your monthly totals are sent to the provider for this question)' : ' on your server'}. Double-check anything important.</div>
      <form className="glass card" onSubmit={submit}>
        <div className="form">
          <input style={{ flex: 1, minWidth: 260 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask a question…" aria-label="Question" />
          <button className="btn" disabled={busy}>{busy ? 'Thinking…' : 'Ask'}</button>
        </div>
        {both && (
          <div className="seg" role="group" aria-label="Which model answers">
            <button type="button" className={!big ? 'on' : ''} onClick={() => setBig(false)}>Local · {ai.model}</button>
            <button type="button" className={big ? 'on' : ''} onClick={() => setBig(true)}>Bigger · {ai.cloud.model}</button>
          </div>
        )}
        <div className="form">{EXAMPLES[book].map((ex) => <button type="button" key={ex} className="btn plain small" onClick={() => ask(ex)} disabled={busy}>{ex}</button>)}</div>
        {error && <div className="error">{error}</div>}
      </form>
      {history.map((h, i) => (
        <section key={i} className="glass card"><div className="muted small">{h.q}</div><div style={{ whiteSpace: 'pre-wrap' }}>{h.a}</div><div className="small muted">— {h.by}</div></section>
      ))}
    </>
  )
}
