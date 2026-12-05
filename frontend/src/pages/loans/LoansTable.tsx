import { ChangeEvent, FormEvent, useState } from 'react'
import { api } from '../../api'
import { iso, money, shortDate } from '../../format'
import { LoanRow, Overview, useKind, span } from './shared'

export function LoansTable({ ov, onChange }: { ov: Overview; onChange: (o: Overview) => void }) {
  const [editing, setEditing] = useState<LoanRow | null>(null)
  return (
    <section className="glass card">
      <div className="toolbar"><h2>{ov.kind === 'auto' ? (ov.loans.length > 1 ? 'Your auto loans' : 'Your auto loan') : 'Your loans'}</h2><span className="small muted">as of today, {shortDate(ov.today)}</span></div>
      <div className="scroll"><table>
        <thead><tr><th>Loan</th><th className="num">Rate</th><th className="num">Principal</th><th className="num">Interest so far</th>
          <th className="num">Owed</th><th className="num">Per day</th><th className="num">Monthly</th><th>Next due</th><th /></tr></thead>
        <tbody>
          {ov.loans.map((l) => (
            <tr key={l.id} className={l.balance <= 0.005 ? 'muted' : ''}>
              <td><b>{l.name}</b> <span className="small muted">{l.loan_type ?? ''}</span></td>
              <td className="num">{l.rate.toFixed(2)}%</td>
              <td className="num">{money(l.principal)}</td>
              <td className="num">{money(l.interest)}</td>
              <td className="num"><b>{money(l.balance)}</b></td>
              <td className="num">{money(l.daily_interest)}</td>
              <td className="num">{money(l.payment)}</td>
              <td>{l.balance <= 0.005 ? <span className="tag">Paid off</span> : l.next_due ? shortDate(l.next_due) : '—'}</td>
              <td><button className="btn plain small" onClick={() => setEditing(l)}>Edit</button></td>
            </tr>
          ))}
          <tr className="sum">
            <td>Total</td><td className="num">{ov.totals.rate?.toFixed(2)}%</td><td className="num">{money(ov.totals.principal)}</td>
            <td className="num">{money(ov.totals.interest)}</td><td className="num">{money(ov.totals.balance)}</td>
            <td className="num">{money(ov.totals.daily_interest)}</td><td className="num">{money(ov.totals.payment)}</td><td /><td />
          </tr>
        </tbody>
      </table></div>
      {editing && <LoanForm loan={editing} onDone={(o) => { onChange(o); setEditing(null) }} onCancel={() => setEditing(null)} />}
    </section>
  )
}

export function LoanForm({ loan, others, onDone, onCancel }: {
  loan?: LoanRow; others?: Overview['other_accounts']; onDone: (o: Overview) => void; onCancel: () => void
}) {
  const K = useKind()
  const auto = K.base.includes('auto')
  const s = loan?.statement
  const [where, setWhere] = useState(others?.[0] ? String(others[0].id) : '')
  const [lender, setLender] = useState(auto ? 'Capital One Auto' : K.servicer)
  const [f, setF] = useState({
    name: loan?.name ?? '', loan_type: loan?.loan_type ?? K.defaultType, rate: loan ? String(loan.rate) : '',
    principal: s ? String(s.principal) : '', interest: s ? String(s.interest) : '0', as_of: s?.date ?? iso(new Date()),
    payment: loan ? String(loan.payment) : '', next_due: s?.next_due ?? '',
  })
  const [error, setError] = useState('')
  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const body = { ...f, rate: Number(f.rate), principal: Number(f.principal), interest: Number(f.interest || 0),
      payment: Number(f.payment || 0), next_due: f.next_due || null, status: loan?.status ?? 'Repayment' }
    const target = loan ? {} : where ? { account_id: Number(where) } : { servicer: lender || K.servicer }
    try { onDone(loan ? await api.put<Overview>(`${K.base}/loan/${loan.id}`, body) : await api.post<Overview>(`${K.base}/loan`, { ...body, ...target })) }
    catch (err) { setError((err as Error).message) }
  }
  const remove = async () => {
    if (loan && confirm(`Remove loan ${loan.name}?`)) onDone(await api.del<Overview>(`${K.base}/loan/${loan.id}`))
  }
  return (
    <form className="sub-card" onSubmit={submit} style={{ gap: 12 }}>
      <b>{loan ? `Edit ${loan.name}` : auto ? 'Set up your auto loan' : 'Add a loan'}</b>
      <div className="small muted">{auto
        ? 'From your lender\'s site or latest statement: the principal balance, the rate, your monthly payment and when the next one is due. Payments after the "as of" date get applied on top.'
        : 'Enter the figures from a statement and its date. Payments after that date get applied on top.'}</div>
      {!loan && (
        <div className="form">
          {others && others.length > 0 && <label className="field">Track it on
            <select value={where} onChange={(e) => setWhere(e.target.value)}>
              {others.map((a) => <option key={a.id} value={a.id}>{a.name}{a.bank ? ' (from your bank)' : ''}</option>)}
              <option value="">A new account…</option>
            </select></label>}
          {!where && <label className="field">Lender<input value={lender} onChange={(e) => setLender(e.target.value)} style={{ width: 180 }} /></label>}
        </div>
      )}
      <div className="form">
        <label className="field">Name<input value={f.name} onChange={set('name')} required placeholder={auto ? 'e.g. Family car' : ''} style={{ width: auto ? 150 : 90 }} /></label>
        <label className="field">Type<input value={f.loan_type} onChange={set('loan_type')} style={{ width: 130 }} /></label>
        <label className="field">Rate %<input type="number" step="0.001" value={f.rate} onChange={set('rate')} required style={{ width: 90 }} /></label>
        <label className="field">Principal<input type="number" step="0.01" value={f.principal} onChange={set('principal')} required style={{ width: 120 }} /></label>
        <label className="field">{auto ? 'Interest owed' : 'Unpaid interest'}<input type="number" step="0.01" value={f.interest} onChange={set('interest')} style={{ width: 110 }} /></label>
        <label className="field">As of<input type="date" value={f.as_of} onChange={set('as_of')} required /></label>
        <label className="field">Monthly payment<input type="number" step="0.01" value={f.payment} onChange={set('payment')} style={{ width: 110 }} /></label>
        <label className="field">Next due<input type="date" value={f.next_due} onChange={set('next_due')} /></label>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="form">
        <button className="btn">Save</button><button type="button" className="btn plain" onClick={onCancel}>Cancel</button>
        {loan && <button type="button" className="btn danger" onClick={remove}>Remove loan</button>}
      </div>
    </form>
  )
}

// ------------------------------------------------------------------ plan
