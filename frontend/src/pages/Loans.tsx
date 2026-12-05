import PhoneMenu from '../components/PhoneMenu'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import DebtTabs from '../components/DebtTabs'
import { money, money0, shortDate } from '../format'
import { Overview, Kind, KINDS, KindCtx, useKind, span } from './loans/shared'
import { ImportPanel } from './loans/ImportPanel'
import { LoansTable, LoanForm } from './loans/LoansTable'
import { PlanCard } from './loans/PlanCard'
import { PaymentsCard } from './loans/PaymentsCard'

export default function Loans({ kind = 'student' }: { kind?: Kind }) {
  return <KindCtx.Provider value={KINDS[kind]}><DebtTabs /><LoansPage key={kind} kind={kind} /></KindCtx.Provider>
}

function LoansPage({ kind }: { kind: Kind }) {
  const K = useKind()
  const auto = kind === 'auto'
  const [ov, setOv] = useState<Overview | null>(null)
  const [error, setError] = useState('')
  const [importing, setImporting] = useState(false)
  const [adding, setAdding] = useState(false)

  const load = useCallback(() => {
    api.get<Overview>(K.base).then((o) => { setOv(o); setError('') }).catch((e) => setError(e.message))
  }, [K.base])
  useEffect(load, [load])

  if (!ov) return <><h1>{K.title}</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const t = ov.totals
  const empty = ov.loans.length === 0

  return (
    <>
      <div className="toolbar">
        <h1>{K.title}</h1>
        <div className="form"><PhoneMenu label="Add / import">
          {!auto && <button className="btn" onClick={() => { setImporting(!importing); setAdding(false) }}>{importing ? 'Close' : empty ? 'Import from Nelnet' : 'Update from statement'}</button>}
          {!(auto && empty) && <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => { setAdding(!adding); setImporting(false) }}>
            {adding ? 'Close' : auto ? '+ Add another auto loan' : '+ Add a loan by hand'}</button>}
        </PhoneMenu></div>
      </div>
      {error && <div className="error">{error}</div>}
      {!auto && (importing || (empty && !adding)) && <ImportPanel onDone={(o) => { setOv(o); setImporting(false) }} firstTime={empty} />}
      {(adding || (auto && empty)) && <LoanForm others={ov.other_accounts} onDone={(o) => { setOv(o); setAdding(false) }} onCancel={() => setAdding(false)} />}

      {!empty && (
        <>
          <div className="tiles">
            <div className="glass tile hero coral">
              <span className="label">Owed today</span>
              <span className="value">{money(t.balance)}</span>
              <span className="sub">{money(t.principal)} principal + {money(t.interest)} interest so far</span>
            </div>
            <div className="glass tile">
              <span className="label">Interest building up</span>
              <span className="value">{money(t.daily_interest)}<span className="small muted"> / day</span></span>
              <span className="sub">≈ {money(t.monthly_interest)} a month · {money0(t.yearly_interest)} a year</span>
            </div>
            <div className="glass tile">
              <span className="label">Average rate</span>
              <span className="value">{t.rate !== null ? `${t.rate.toFixed(2)}%` : '—'}</span>
              <span className="sub">{auto && ov.loans.length < 2 ? 'yearly, simple interest' : 'weighted by what you owe on each loan'}</span>
            </div>
            <div className="glass tile">
              <span className="label">Next payment</span>
              <span className="value">{money(t.due_next)}</span>
              <span className="sub">{t.next_due ? `due ${shortDate(t.next_due)}` : 'nothing due'} · regular {money(t.payment)}/mo</span>
            </div>
          </div>

          <LoansTable ov={ov} onChange={setOv} />
          <PlanCard ov={ov} auto={auto} />
          <PaymentsCard ov={ov} onChange={setOv} />
          {auto ? (
            <div className="small muted">
              Interest is worked out the way most auto lenders do it: simple daily interest on the principal (rate ÷ 365 per day), and each
              payment covers the interest built up since the last one before any principal, so paying early or extra saves interest.
              Payments found in your bank since {ov.accounts[0]?.statement_date ? shortDate(ov.accounts[0].statement_date) : 'the statement date'} are
              applied automatically. Every few months, edit the loan with the balance from your lender to keep it to the cent.
              The balance counts toward your net worth on <Link to="/accounts">Accounts &amp; net worth</Link>.
            </div>
          ) : (
            <div className="small muted">
              Interest is worked out the way federal loans do it: simple daily interest on the principal (rate ÷ 365.25 per day),
              and each payment covers the interest first. Payments found in your bank since {ov.accounts[0]?.statement_date ? shortDate(ov.accounts[0].statement_date) : 'the statement'} are
              applied automatically. Re-import a fresh statement every few months to keep everything to the cent. The total also counts
              toward your net worth on <Link to="/accounts">Accounts &amp; net worth</Link>.
            </div>
          )}
        </>
      )}
    </>
  )
}

// ------------------------------------------------------------------ import
