import { Link } from 'react-router-dom'
import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Account, api } from '../api'
import { useApp } from '../App'
import { iso, money, shortDate } from '../format'

const TYPES = [['checking', 'Checking'], ['savings', 'Savings'], ['credit', 'Credit card'], ['loan', 'Loan'],
  ['investment', 'Investment'], ['other', 'Other']]

export default function Accounts() {
  const { book, reloadSync } = useApp()
  const [accounts, setAccounts] = useState<Account[]>([])
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api.get<Account[]>('/api/accounts').then(setAccounts).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const patch = async (a: Account, body: Record<string, unknown>) => {
    setError('')
    try {
      await api.patch(`/api/accounts/${a.id}`, body)
      load()
      reloadSync()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const unassigned = accounts.filter((a) => !a.book)
  const mine = accounts.filter((a) => a.book === book)

  return (
    <>
      <h1>Accounts</h1>
      {error && <div className="error">{error}</div>}
      {unassigned.length > 0 && (
        <section className="glass card">
          <h2>New from SimpleFIN — where does each belong?</h2>
          <p className="muted small" style={{ margin: 0 }}>Transactions from an account only show up once it's in a book. Put the joint account in House.</p>
          <div className="list">
            {unassigned.map((a) => (
              <div className="item" key={a.id}>
                <div style={{ flex: '1 1 220px' }}><div style={{ fontWeight: 600 }}>{a.label}</div>
                  <div className="muted small">{a.institution} · {money(a.balance)}</div></div>
                <select aria-label="Type" value={a.type} onChange={(e) => patch(a, { type: e.target.value })}>
                  {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
                <button className="btn" onClick={() => patch(a, { book: 'personal' })}>Personal</button>
                <button className="btn" onClick={() => patch(a, { book: 'house' })}>House</button>
                <button className="btn plain" onClick={() => patch(a, { book: 'personal', hidden: true })}>Ignore</button>
              </div>
            ))}
          </div>
        </section>
      )}

      {mine.length > 0 && (
        <div className="bank-cards" role="list" aria-label="Your accounts">
          {mine.filter((a) => !a.hidden).map((a) => <BankCard key={a.id} a={a} />)}
          <a className="bank-card add" href="#add-account" role="listitem">+ Add an account</a>
        </div>
      )}

      <section className="glass card">
        <h2>{book === 'personal' ? 'Personal accounts' : 'House accounts'}</h2>
        {mine.length === 0 && <div className="empty"><img className="art" src="/art/wallet.webp" alt="" width={260} height={150} />None yet. Connect SimpleFIN in Settings, or add one by hand below.</div>}
        <div className="list">
          {mine.map((a) => <AccountRow key={a.id} a={a} patch={patch} reload={load} />)}
        </div>
      </section>

      <AddManual onDone={load} />
    </>
  )
}

const CARD_STYLE: Record<string, [string, string]> = {
  checking: ['indigo', 'Checking'], savings: ['violet', 'Savings'], credit: ['amber', 'Credit'],
  loan: ['coral', 'Loan'], investment: ['teal', 'Invest'], other: ['indigo', 'Account'],
}

/** An account drawn like the kit's bank cards. Debts show what's owed. */
function BankCard({ a }: { a: Account }) {
  const [variant, mark] = CARD_STYLE[a.type] ?? CARD_STYLE.other
  const owed = a.type === 'loan' || a.type === 'credit'
  return (
    <a className={`bank-card ${variant}`} href={`#acct-${a.id}`} role="listitem" aria-label={`${a.label}, ${money(a.balance)}`}>
      <span className="bc-name">{a.label}</span>
      <span className="bc-sub">{a.institution ?? (a.is_manual ? 'Entered by hand' : '')}</span>
      <span className="bc-dots" aria-hidden="true">•••• •••• {a.balance_date ? `as of ${shortDate(a.balance_date)}` : ''}</span>
      <span className="bc-bal">{owed ? money(Math.abs(a.balance)) : money(a.balance)}{owed && <span className="bc-owed"> owed</span>}</span>
      <span className="bc-mark">{mark}</span>
    </a>
  )
}

function AccountRow({ a, patch, reload }: { a: Account; patch: (a: Account, b: Record<string, unknown>) => void; reload: () => void }) {
  const [open, setOpen] = useState(false)
  const [bal, setBal] = useState('')
  const [balDate, setBalDate] = useState(iso(new Date()))
  const [loan, setLoan] = useState({ rate: a.interest_rate ?? '', orig: a.original_principal ?? '', pay: a.monthly_payment ?? '' })
  const [name, setName] = useState(a.display_name ?? '')

  const saveBalance = async (e: FormEvent) => {
    e.preventDefault()
    await api.post(`/api/accounts/${a.id}/balance`, { balance: bal, date: balDate })
    setBal('')
    reload()
  }
  const remove = async () => {
    if (!confirm(`Delete ${a.label} and its history?`)) return
    await api.del(`/api/accounts/${a.id}`)
    reload()
  }

  return (
    <div className="item" id={`acct-${a.id}`} style={{ flexDirection: 'column', flexWrap: 'nowrap', alignItems: 'stretch', scrollMarginTop: 24 }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 220px' }}>
          <div style={{ fontWeight: 600 }}>{a.label} {a.hidden && <span className="tag">hidden</span>} {a.is_manual && <span className="tag">entered by hand</span>}</div>
          <div className="muted small">{a.institution ?? TYPES.find(([v]) => v === a.type)?.[1]} {a.balance_date ? `· as of ${shortDate(a.balance_date)}` : ''}</div>
        </div>
        <div style={{ fontWeight: 600 }}>{money(a.balance)}</div>
        <button className="btn plain" onClick={() => setOpen(!open)}>{open ? 'Done' : 'Edit'}</button>
      </div>
      {open && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, paddingTop: 12 }}>
          <div className="form">
            <label className="field">Name<input value={name} placeholder={a.name} onChange={(e) => setName(e.target.value)}
              onBlur={() => patch(a, { display_name: name })} /></label>
            <label className="field">Type<select value={a.type} onChange={(e) => patch(a, { type: e.target.value })}>
              {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
            <label className="field">Book<select value={a.book ?? ''} onChange={(e) => patch(a, { book: e.target.value })}>
              <option value="personal">Personal</option><option value="house">House</option></select></label>
            <button className="btn plain" onClick={() => patch(a, { hidden: !a.hidden })}>{a.hidden ? 'Show' : 'Hide'}</button>
            {a.is_manual && <button className="btn danger" onClick={remove}>Delete</button>}
          </div>
          {a.loans_tracked && (
            <div className="small muted">
              This balance comes from your loans in the <Link to="/debt">Debt</Link> section and updates every day as interest builds and payments post.
            </div>
          )}
          {(a.type === 'investment' || a.type === 'savings') && (
            <div className="form">
              <label className="field">Tax treatment<select value={a.tax_type ?? ''} onChange={(e) => patch(a, { tax_type: e.target.value })}>
                <option value="">Not set</option><option value="roth_ira">Roth IRA</option><option value="trad_ira">Traditional IRA</option>
                <option value="401k">401(k) / 403(b) / TSP</option><option value="roth_401k">Roth 401(k)</option><option value="hsa">HSA</option>
                <option value="529">529 college</option><option value="brokerage">Taxable brokerage</option></select></label>
            </div>
          )}
          {a.type === 'credit' && (
            <div className="form">
              <label className="field">Card APR %<input type="number" step="0.01" value={loan.rate} onChange={(e) => setLoan({ ...loan, rate: e.target.value })} style={{ width: 110 }} /></label>
              <button className="btn plain" onClick={() => patch(a, { interest_rate: loan.rate === '' ? undefined : loan.rate })}>Save APR</button>
              <span className="small muted">Used for Principal vs interest and payoff estimates.</span>
            </div>
          )}
          {a.type === 'loan' && !a.loans_tracked && (
            <div className="form">
              <label className="field">Interest rate %<input type="number" step="0.001" value={loan.rate} onChange={(e) => setLoan({ ...loan, rate: e.target.value })} style={{ width: 110 }} /></label>
              <label className="field">Original amount<input type="number" step="0.01" value={loan.orig} onChange={(e) => setLoan({ ...loan, orig: e.target.value })} style={{ width: 140 }} /></label>
              <label className="field">Monthly payment<input type="number" step="0.01" value={loan.pay} onChange={(e) => setLoan({ ...loan, pay: e.target.value })} style={{ width: 140 }} /></label>
              <button className="btn" onClick={() => patch(a, {
                interest_rate: loan.rate === '' ? undefined : loan.rate, original_principal: loan.orig === '' ? undefined : loan.orig,
                monthly_payment: loan.pay === '' ? undefined : loan.pay,
              })}>Save loan details</button>
            </div>
          )}
          {!a.loans_tracked && <form className="form" onSubmit={saveBalance}>
            <label className="field">{a.is_manual ? 'Balance or value' : 'Record a balance by hand'}
              <input type="number" step="0.01" value={bal} onChange={(e) => setBal(e.target.value)} required style={{ width: 160 }} /></label>
            <label className="field">As of<input type="date" value={balDate} onChange={(e) => setBalDate(e.target.value)} required /></label>
            <button className="btn plain">Save balance</button>
          </form>}
        </div>
      )}
    </div>
  )
}

function AddManual({ onDone }: { onDone: () => void }) {
  const { book } = useApp()
  const [form, setForm] = useState({ name: '', type: 'investment', balance: '' })
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.post('/api/accounts', { name: form.name, type: form.type, balance: form.balance || '0', book })
      setForm({ name: '', type: form.type, balance: '' })
      onDone()
    } catch (err) {
      setError((err as Error).message)
    }
  }
  return (
    <form className="glass card" id="add-account" onSubmit={submit} style={{ scrollMarginTop: 24 }}>
      <h2>Add an account by hand</h2>
      <p className="muted small" style={{ margin: 0 }}>For investments, a 401(k), or a loan SimpleFIN doesn't cover. For a loan, enter what you still owe.</p>
      <div className="form">
        <label className="field">Name<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <label className="field">Type<select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
          {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label className="field">Current value<input type="number" step="0.01" value={form.balance} onChange={(e) => setForm({ ...form, balance: e.target.value })} style={{ width: 160 }} /></label>
        <button className="btn">Add</button>
      </div>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
