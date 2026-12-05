import PhoneMenu from '../components/PhoneMenu'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ReviewTx, Tx, WeekWrap } from '../api'
import { useApp } from '../App'
import SmartSort, { SmartSortButton } from '../components/SmartSort'
import { CategoryBadge } from '../components/Icons'
import { money, money0, shortDate } from '../format'

const SOURCE: Record<string, string> = { rule: 'rule', history: 'learned', ai: 'AI', manual: 'you' }

export default function Review() {
  const { book, categories, reloadReview } = useApp()
  const [data, setData] = useState<{ items: ReviewTx[]; count: number; wrap: WeekWrap | null } | null>(null)
  const [smart, setSmart] = useState(false)
  const [offer, setOffer] = useState<{ id: number; payee: string; n: number; cat: string } | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get<{ items: ReviewTx[]; count: number; wrap: WeekWrap | null }>('/api/review', { book })
      .then((d) => { setData(d); setError('') }).catch((e) => setError(e.message || 'Couldn\'t load the Review inbox.'))
    reloadReview()
  }, [book, reloadReview])
  useEffect(load, [load])

  // every action reports its own failure instead of failing silently
  const run = async (fn: () => Promise<unknown>) => {
    setError('')
    try { await fn() } catch (e) { setError((e as Error).message || 'That didn\'t work. Try again.') }
  }
  const accept = (ids: number[]) => run(async () => { await api.post('/api/review/accept', { book, ids }); load() })
  const setCat = (t: ReviewTx, cid: string) => run(async () => {
    const out = await api.patch<Tx>(`/api/transactions/${t.id}`, { category_id: Number(cid) })
    if (out.same_payee) setOffer({ id: t.id, payee: t.payee, n: out.same_payee, cat: out.category ?? '' })
    load()
  })
  const applyPayee = () => run(async () => {
    if (!offer) return
    await api.post(`/api/review/apply-payee/${offer.id}`)
    setOffer(null)
    load()
  })
  const allDone = () => run(async () => { await api.post('/api/review/all', { book }); load() })
  const finishWeek = () => run(async () => { await api.post('/api/review/finish-week', { book }); load() })
  const cats = categories.filter((c) => c.book === book)

  return (
    <>
      <div className="toolbar">
        <h1>Review</h1>
        <div className="form">
          <PhoneMenu label="Actions">
            <SmartSortButton onOpen={() => setSmart(true)} />
            {data && data.count > 0 && <button className="btn plain" onClick={allDone}>Mark all {data.count} reviewed</button>}
          </PhoneMenu>
        </div>
      </div>
      {smart && <SmartSort onClose={() => setSmart(false)} onApplied={load} />}
      {error && <div className="error">{error}</div>}
      {data?.wrap && <WrapCard w={data.wrap} onFinish={finishWeek} />}
      {offer && (
        <div className="glass banner info">
          <span>Also put the {offer.n} other {offer.payee} transaction{offer.n > 1 ? 's' : ''} in {offer.cat}?</span>
          <span><button className="btn" onClick={applyPayee}>Yes, update them</button> <button className="btn plain" onClick={() => setOffer(null)}>No</button></span>
        </div>
      )}
      {data && data.count === 0 && !data.wrap && <div className="glass card empty">You're all caught up. New transactions show up here after each bank sync.</div>}
      {data && data.items.length > 0 && (
        <section className="glass card" style={{ padding: '6px 0' }}>
          {data.items.map((t) => (
            <div className={'tx' + (t.shaky ? ' shaky' : '')} key={t.id}>
              {(() => { const c = cats.find((x) => x.id === t.category_id); return <CategoryBadge name={c?.name} color={c?.color} /> })()}
              <div className="who">
                <div className="name">{t.payee}</div>
                <div className="raw">{shortDate(t.posted)} · {t.account}
                  {t.cat_source && <span className="tag">{SOURCE[t.cat_source] ?? t.cat_source}{t.cat_source === 'ai' && t.cat_confidence != null ? ` ${Math.round(t.cat_confidence * 100)}%` : ''}</span>}
                  {t.shaky && <span className="tag tag-warn">{t.category ? 'check this' : 'needs a category'}</span>}
                </div>
              </div>
              <div className="ctl">
                <select aria-label="Category" value={t.category_id ?? ''} onChange={(e) => e.target.value && setCat(t, e.target.value)} style={{ minHeight: 32, maxWidth: 190 }}>
                  <option value="">Choose…</option>
                  {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <span className={'amt' + (t.amount > 0 ? ' in' : '')} style={{ minWidth: 86, textAlign: 'right' }}>{t.amount > 0 ? '+' : ''}{money(t.amount)}</span>
                <button className="btn small" disabled={!t.category_id} onClick={() => accept([t.id])} aria-label="Looks right">✓</button>
              </div>
            </div>
          ))}
        </section>
      )}
    </>
  )
}

function WrapCard({ w, onFinish }: { w: WeekWrap; onFinish: () => void }) {
  const diff = w.typical_week ? w.spent - w.typical_week : null
  const over = w.budgets.filter((b) => b.state !== 'ok')
  return (
    <section className="glass card wrap-card">
      <div className="toolbar">
        <h2>Wrap up your week · {shortDate(w.start)}–{shortDate(w.end)}</h2>
        <button className="btn" onClick={onFinish}>Finish week</button>
      </div>
      <div className="tiles">
        <div className="tile"><div className="label">Spent</div><div className="value">{money0(w.spent)}</div>
          <div className={'sub' + (diff && diff > 0 ? ' up' : '')}>{diff == null ? '—' : `${diff > 0 ? '▲' : '▼'} ${money0(Math.abs(diff))} vs a usual week`}</div></div>
        {w.book === 'personal' && <div className="tile"><div className="label">Savings rate</div>
          <div className={'value ' + ((w.savings_rate ?? 0) >= 0 ? 'good' : 'up')}>{w.savings_rate == null ? '—' : `${w.savings_rate}%`}</div>
          <div className="sub">{money0(w.income)} in</div></div>}
        <div className="tile"><div className="label">To review</div><div className="value">{w.to_review}</div>
          <div className="sub">{w.shaky ? `${w.shaky} need a closer look` : 'nothing shaky'}</div></div>
      </div>
      <div className="wrap-lists">
        {over.length > 0 && <div><h3>Budgets</h3>{over.map((b) => <div className="line small" key={b.id}><span>{b.name}</span>
          <span className={b.state === 'over' ? 'up' : 'warn-text'}>{money0(b.spent)} / {money0(b.amount)}</span></div>)}<Link to="/budgets" className="small">All budgets →</Link></div>}
        {w.large.length > 0 && <div><h3>Big charges</h3>{w.large.map((l) => <div className="line small" key={l.id}><span>{l.payee}</span><span>{money(l.amount)}</span></div>)}</div>}
        {(w.new_subscriptions.length > 0 || w.price_increases.length > 0) && <div><h3>Subscriptions</h3>
          {w.new_subscriptions.map((s) => <div className="line small" key={s.name}><span>New: {s.name}</span><span>{money(s.amount)} {s.frequency}</span></div>)}
          {w.price_increases.map((s) => <div className="line small" key={s.name}><span>Price up: {s.name}</span><span className="up">{s.was ? `${money(s.was)} → ` : ''}{money(s.amount)}</span></div>)}
          <Link to="/bills" className="small">Bills & subscriptions →</Link></div>}
        {w.duplicates > 0 && <div><h3>Possible duplicates</h3><div className="small">{w.duplicates} pair{w.duplicates > 1 ? 's' : ''} to check. <Link to="/duplicates">Review →</Link></div></div>}
      </div>
    </section>
  )
}
