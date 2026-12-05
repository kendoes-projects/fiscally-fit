import { ChangeEvent, useRef, useState } from 'react'
import { api } from '../../api'
import { money, shortDate } from '../../format'
import { Overview, Parsed, useKind } from './shared'

export function ImportPanel({ onDone, firstTime }: { onDone: (o: Overview) => void; firstTime: boolean }) {
  const K = useKind()
  const [parsed, setParsed] = useState<Parsed | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  const read = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    setBusy(true); setError(''); setParsed(null)
    const fd = new FormData()
    fd.append('file', f)
    try { setParsed(await api.post<Parsed>(`${K.base}/import`, fd)) } catch (err) { setError((err as Error).message) }
    setBusy(false)
    if (fileRef.current) fileRef.current.value = ''
  }
  const save = async () => {
    if (!parsed) return
    setBusy(true)
    try { onDone(await api.post<Overview>(`${K.base}/statement`, { servicer: parsed.servicer ?? 'Student loans', loans: parsed.loans })) }
    catch (err) { setError((err as Error).message) }
    setBusy(false)
  }
  const n = (k: string) => (parsed?.loans ?? []).reduce((s, l) => s + Number(l[k] ?? 0), 0)

  return (
    <section className="glass card">
      {firstTime && <img className="art" src="/art/team.webp" alt="" width={260} height={177} style={{ alignSelf: 'center' }} />}
      <h2>{firstTime ? 'Bring in your loans' : 'Update from a new statement'}</h2>
      <ol className="small muted" style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 4 }}>
        <li>Nelnet borrowers: on nelnet.studentaid.gov, open <b>My Loans</b> and expand every loan group. (Other servicers: add your loans by hand below.)</li>
        <li>Print the page and choose <b>Save as PDF</b>.</li>
        <li>Pick that PDF here. You'll see what was found before anything is saved.</li>
      </ol>
      <div className="form">
        <label className="btn plain" style={{ display: 'inline-flex', alignItems: 'center' }}>
          {busy ? 'Reading…' : 'Choose the PDF'}
          <input ref={fileRef} type="file" accept="application/pdf,.pdf,.txt" onChange={read} hidden disabled={busy} />
        </label>
      </div>
      {error && <div className="error">{error}</div>}
      {parsed && (
        <>
          <div className="small">Found <b>{parsed.loans.length} loans</b> at {parsed.servicer ?? 'your servicer'}, figures as of <b>{parsed.as_of ? shortDate(parsed.as_of) : '?'}</b>:</div>
          <div className="scroll"><table>
            <thead><tr><th>Loan</th><th>Type</th><th className="num">Rate</th><th className="num">Principal</th><th className="num">Interest</th><th className="num">Monthly</th><th>Next due</th></tr></thead>
            <tbody>
              {parsed.loans.map((l) => (
                <tr key={String(l.name)}>
                  <td>{String(l.name)}</td><td>{String(l.loan_type ?? '')}</td><td className="num">{Number(l.rate).toFixed(3)}%</td>
                  <td className="num">{money(Number(l.principal))}</td><td className="num">{money(Number(l.interest))}</td>
                  <td className="num">{money(Number(l.payment))}</td><td>{l.next_due ? shortDate(String(l.next_due)) : '—'}</td>
                </tr>
              ))}
              <tr className="sum"><td colSpan={3}>Total {money(n('principal') + n('interest'))}</td><td className="num">{money(n('principal'))}</td>
                <td className="num">{money(n('interest'))}</td><td className="num">{money(n('payment'))}</td><td /></tr>
            </tbody>
          </table></div>
          <div className="small muted">Check the total against your servicer's "Current Balance". Saving replaces your loans' figures with these; payments after this date are still counted.</div>
          <div className="form"><button className="btn" onClick={save} disabled={busy}>Use these numbers</button>
            <button className="btn plain" onClick={() => setParsed(null)}>Cancel</button></div>
        </>
      )}
    </section>
  )
}

// ------------------------------------------------------------------ loans table
