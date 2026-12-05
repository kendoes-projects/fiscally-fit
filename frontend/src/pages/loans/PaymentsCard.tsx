import { FormEvent, Fragment, useState } from 'react'
import { api } from '../../api'
import { iso, money, shortDate } from '../../format'
import { PaymentRow, Overview, useKind, span } from './shared'

export function PaymentsCard({ ov, onChange }: { ov: Overview; onChange: (o: Overview) => void }) {
  const K = useKind()
  const acct = ov.accounts[0]
  const [f, setF] = useState({ date: iso(new Date()), amount: '', note: '' })
  const [match, setMatch] = useState(acct?.match ?? '')
  const [open, setOpen] = useState<number | null>(null)
  const add = async (e: FormEvent) => {
    e.preventDefault()
    onChange(await api.post<Overview>(`${K.base}/payments`, { account_id: acct.id, date: f.date, amount: Number(f.amount), note: f.note || null }))
    setF({ ...f, amount: '', note: '' })
  }
  const saveMatch = async () => { if (acct && match !== acct.match) onChange(await api.put<Overview>(`${K.base}/accounts/${acct.id}`, { match })) }
  const toggle = async (p: PaymentRow) => onChange(await api.patch<Overview>(`${K.base}/payments/${p.id}`, { ignored: !p.ignored }))
  const remove = async (p: PaymentRow) => { if (confirm('Delete this payment?')) onChange(await api.del<Overview>(`${K.base}/payments/${p.id}`)) }

  return (
    <section className="glass card">
      <h2>Payments</h2>
      <div className="form">
        <label className="field">Find payments in my bank that mention
          <input value={match} onChange={(e) => setMatch(e.target.value)} onBlur={saveMatch} placeholder={K.match} style={{ width: 220 }} /></label>
        <span className="small muted" style={{ paddingBottom: 10 }}>Separate several words with commas, {K.matchHint}.</span>
      </div>
      {ov.payments.length === 0 && <div className="small muted">No payments since the statement yet. They'll show up here after your bank syncs.</div>}
      <div className="list">
        {ov.payments.map((p) => (
          <div key={p.id} className="item" style={{ flexDirection: 'column', alignItems: 'stretch', opacity: p.ignored ? 0.55 : 1 }}>
            <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="small muted" style={{ width: 56 }}>{shortDate(p.date)}</span>
              <span style={{ flex: '1 1 200px' }}>
                <b>{money(p.amount)}</b> <span className="tag">{p.source === 'bank' ? 'From your bank' : 'Added by hand'}</span>
                {p.ignored && <span className="tag">Not counted</span>}
                {!p.ignored && !p.counted && <span className="tag">Before the statement</span>}
                <div className="small muted">{p.note}{p.counted && p.interest !== null ? ` · ${money(p.interest)} to interest, ${money(p.principal)} to principal` : ''}</div>
              </span>
              {p.counted && p.split.length > 0 && <button className="btn plain small" onClick={() => setOpen(open === p.id ? null : p.id)}>{open === p.id ? 'Hide' : 'Split'}</button>}
              {p.source === 'bank'
                ? <button className="btn plain small" onClick={() => toggle(p)}>{p.ignored ? 'Count it' : "Not a loan payment"}</button>
                : <button className="btn danger small" onClick={() => remove(p)}>Delete</button>}
            </div>
            {open === p.id && (
              <div className="small" style={{ display: 'grid', gridTemplateColumns: 'auto 1fr 1fr', gap: '2px 16px', paddingTop: 8 }}>
                <b>Loan</b><b className="num">Interest</b><b className="num">Principal</b>
                {p.split.map((x) => <Fragment key={x.name}><span>{x.name}</span><span className="num">{money(x.interest)}</span><span className="num">{money(x.principal)}</span></Fragment>)}
              </div>
            )}
          </div>
        ))}
      </div>
      <form className="form" onSubmit={add}>
        <label className="field">Add a payment<input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} required /></label>
        <label className="field">Amount<input type="number" step="0.01" min={0.01} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required style={{ width: 110 }} /></label>
        <label className="field">Note<input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="Extra payment" style={{ width: 160 }} /></label>
        <button className="btn plain">Add</button>
      </form>
      {ov.kind === 'auto'
        ? <div className="small muted">When you pay extra, tell your lender to put it toward principal (not next month's payment), or it may just push your next due date back.</div>
        : <div className="small muted">Extra amounts beyond what's due are applied in your plan's order. Ask your servicer to apply extra payments the same way
          (most have a "payment instructions" setting on their site).</div>}
    </section>
  )
}
