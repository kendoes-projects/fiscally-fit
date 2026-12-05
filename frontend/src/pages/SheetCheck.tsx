import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { money, shortDate } from '../format'

interface Fix { action: string; label: string; [k: string]: unknown }
interface Row { id: number; posted: string; amount: number; payee: string; account: string; typed: boolean; adjustment: boolean }
interface Finding {
  id: string; kind: 'duplicate' | 'typed_bank' | 'two_bills' | 'spike'; category: string; month: string; month_label: string
  why: string; rows: Row[]; extra: number; fix: Fix | null; alts: Fix[]; dismissed: boolean
}
interface AiReport {
  model: string; made: string; summary: string
  verdicts: Record<string, { verdict: 'double' | 'fine' | 'unsure'; reason: string }>
  missed: { category: string; month: string; reason: string }[]
}
interface Result { year: number; findings: Finding[]; possible_extra: number; dismissed: number; ai: AiReport | null }

const KIND: Record<Finding['kind'], string> = {
  duplicate: 'Same charge twice', typed_bank: 'Typed-in value + bank charge',
  two_bills: 'Two bills in one month', spike: 'Much higher than usual',
}
const VERDICT = { double: 'AI: counted twice', fine: 'AI: looks fine', unsure: 'AI: not sure' }

export default function SheetCheck({ year, onChanged, onClose }: { year: number; onChanged: () => void; onClose: () => void }) {
  const [res, setRes] = useState<Result | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState('')
  const [showOk, setShowOk] = useState(false)

  const load = useCallback(() => {
    api.get<Result>('/api/house/sheet-check', { year, all: showOk }).then(setRes).catch((e) => setError(e.message))
  }, [year, showOk])
  useEffect(load, [load])

  const fix = async (f: Finding, x: Fix) => {
    setBusy(f.id); setError('')
    try {
      const r = await api.post<{ message: string }>('/api/house/sheet-check/fix', x)
      setNote(`${f.category}, ${f.month_label}: ${r.message}`); load(); onChanged()
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  const dismiss = async (f: Finding) => {
    await api.post('/api/house/sheet-check/dismiss', { id: f.id, undo: f.dismissed }).catch(() => {})
    load()
  }
  const askAi = async () => {
    setBusy('ai'); setError('')
    try { await api.post(`/api/house/sheet-check/ai?year=${year}`, {}); load() }
    catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }

  const ai = res?.ai
  const open = res?.findings.filter((f) => !f.dismissed) ?? []
  return (
    <section className="glass card sheet-check">
      <div className="toolbar" style={{ marginBottom: 4 }}>
        <h2 style={{ margin: 0 }}>Double-count check · {year}</h2>
        <div className="form">
          <button className="btn" disabled={busy === 'ai' || !res?.findings.length && !!ai} onClick={askAi}>
            {busy === 'ai' ? 'The AI is checking…' : ai ? 'Ask the AI again' : 'Have the AI verify'}
          </button>
          <button className="btn plain small" onClick={onClose}>Close</button>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      {note && <div className="small" style={{ color: 'var(--green)' }}>{note}</div>}
      {!res && !error && <div className="muted">Checking…</div>}
      {res && (
        <div className="small muted">
          {open.length
            ? <>Found {open.length} thing{open.length === 1 ? '' : 's'} to look at — up to <strong>{money(res.possible_extra)}</strong> may be counted twice.</>
            : 'Nothing looks counted twice. 🎉'}
          {' '}<label style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
            <input type="checkbox" style={{ width: 14 }} checked={showOk} onChange={(e) => setShowOk(e.target.checked)} />
            show ones I marked fine{res.dismissed ? ` (${res.dismissed})` : ''}</label>
        </div>
      )}
      {ai && (
        <div className="check-ai small">
          <strong>AI check</strong> <span className="muted">({ai.model}, {ai.made.replace('T', ' ')})</span>
          <div>{ai.summary}</div>
          {ai.missed.length > 0 && (
            <div style={{ marginTop: 4 }}>Also worth a look:
              <ul style={{ margin: '2px 0 0 18px', padding: 0 }}>
                {ai.missed.map((m, i) => <li key={i}><strong>{m.category}, {m.month}</strong> — {m.reason}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}
      <div className="list">
        {res?.findings.map((f) => {
          const v = ai?.verdicts[f.id]
          return (
            <div key={f.id} className={`check-item${f.dismissed ? ' muted' : ''}`}>
              <div className="check-head">
                <strong>{f.category} · {f.month_label}</strong>
                <span className={`tag k-${f.kind}`}>{KIND[f.kind]}</span>
                {v && <span className={`tag v-${v.verdict}`} title={v.reason}>{VERDICT[v.verdict]}</span>}
              </div>
              <div className="small">{f.why}</div>
              {v && <div className="small muted">AI: {v.reason}</div>}
              <div className="check-rows small muted">
                {f.rows.map((r) => (
                  <span key={r.id}>{shortDate(r.posted)} · {r.payee || '—'} · {r.typed ? 'typed in' : r.account} · {money(r.amount)}</span>
                ))}
              </div>
              <div className="check-actions">
                {[f.fix, ...f.alts].filter((x): x is Fix => !!x).map((x, i) => (
                  <button key={i} className={`btn small${i ? ' plain' : ''}`} disabled={busy === f.id || f.dismissed} onClick={() => fix(f, x)}>{x.label}</button>
                ))}
                <button className="btn plain small" onClick={() => dismiss(f)}>{f.dismissed ? 'Check this again' : 'This is fine'}</button>
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}
