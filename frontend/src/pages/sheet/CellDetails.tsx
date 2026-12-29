import { KeyboardEvent, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { money, MONTHS, shortDate } from '../../format'
import { DetailTx, Detail, DetailAsk, cents, partOf, shareTotal, lastDay, ym, monthName } from './shared'

export function CellDetails({ year, ask, people, onClose, onChanged }: {
  year: number; ask: DetailAsk; people: { a: string; b: string }; onClose: () => void; onChanged: () => void
}) {
  const [data, setData] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [adjust, setAdjust] = useState<{ count: number; months: string[] } | null>(null)
  const [days, setDays] = useState('5')
  const [tick, setTick] = useState(0)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    api.get<Detail>('/api/house/grid/cell', { year, month: ask.month, key: ask.key, kind: ask.kind })
      .then((d) => { setData(d); if (d.early_days) setDays(String(d.early_days)) }).catch((e) => setError(e.message))
  }, [year, ask, tick])
  const refresh = () => { setTick((n) => n + 1); onChanged() }
  const setLocked = async (locked: boolean) => {
    if (!ask.key) return
    const [, category, split, who] = ask.key.split(':')  // row key: kind:category:split:contributor
    try {
      await api.put('/api/house/grid/lock', { year, month: ask.month, category_id: Number(category), split,
        contributor: who || null, locked })
      refresh()
    } catch (e) { setError((e as Error).message) }
  }

  const here = ym(year, ask.month)
  const prev = ym(ask.month === 1 ? year - 1 : year, ask.month === 1 ? 12 : ask.month - 1)
  const next = ym(ask.month === 12 ? year + 1 : year, ask.month === 12 ? 1 : ask.month + 1)
  const setEarly = async (n: number) => {
    if (!data?.category_id) return
    try {
      const r = await api.put<{ early_days: number | null; adjustments: number; adjustment_months: string[] }>(
        `/api/categories/${data.category_id}/early-days`, { days: n })
      setNote(r.early_days ? `${data.category_name} payments on the 1st–${r.early_days}th now count for the month before.`
        : `${data.category_name} payments count for the month they were paid again.`)
      setAdjust(r.early_days && r.adjustments ? { count: r.adjustments, months: r.adjustment_months } : null)
      refresh()
    } catch (e) { setError((e as Error).message) }
  }
  const clearAdjust = async () => {
    if (!data?.category_id) return
    try {
      const r = await api.post<{ removed: number }>(`/api/categories/${data.category_id}/clear-adjustments`, {})
      setNote(`Removed ${r.removed} old adjustment${r.removed === 1 ? '' : 's'}.`); setAdjust(null); refresh()
    } catch (e) { setError((e as Error).message) }
  }
  const pin = async (t: DetailTx, month: string) => {
    try {
      await api.patch(`/api/transactions/${t.id}`, { for_month: month === t.posted_month && !data?.early_days ? '' : month })
      setNote(`${t.payee || 'That payment'} now counts for ${monthName(month)}.`); refresh()
    } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const start = `${year}-${String(ask.month).padStart(2, '0')}-01`
  const link = ask.category
    ? `/transactions?category=${encodeURIComponent(ask.category)}&start=${start}&end=${lastDay(year, ask.month)}`
    : `/transactions?start=${start}&end=${lastDay(year, ask.month)}`
  const person = ask.person
  const isShare = !!person && ask.kind === 'bill'
  const txs = (data?.transactions ?? []).filter((t) => !(ask.owes && person && t.contributor !== person))
  const bank = txs.filter((t) => !t.manual && !t.not_counted).length
  const typed = txs.filter((t) => t.manual).length
  const who = (c: string | null) => (c === 'a' ? people.a : c === 'b' ? people.b : 'Not tagged')

  return (
    <div className="overlay" onClick={onClose}>
      <div className="detail-panel receipt" role="dialog" aria-modal="true" aria-label={`${ask.title}, ${MONTHS[ask.month - 1]} ${year}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="receipt-top">
        <div className="detail-head">
          <div>
            <h2 style={{ margin: 0 }}>{ask.title}</h2>
            <div className="small muted">{MONTHS[ask.month - 1]} {year}</div>
          </div>
          <button ref={closeRef} className="btn plain small" onClick={onClose}>Close</button>
        </div>
        {ask.note && <div className="small muted">{ask.note}</div>}
        {error && <div className="error">{error}</div>}
        {!data && !error && <div className="muted">Loading…</div>}
        {data && (
          <>
            {txs.length === 0
              ? <div className="muted">Nothing recorded this month.</div>
              : <div className="list">
                  {txs.map((t) => (
                    <div key={t.id} className={`item detail-item${t.not_counted ? ' not-counted' : ''}`}>
                      <span className="detail-date small muted">{shortDate(t.posted)}</span>
                      <span className="detail-main">
                        <span>{t.payee || t.description || '(no description)'}</span>
                        <span className="small muted">
                          {t.manual ? 'Typed in on the spreadsheet' : t.account}
                          {!ask.key && !ask.owes && ` · ${t.row}`}
                          {t.split && (t.split !== '50/50' || isShare) && !(t.split_code === 'a' || t.split_code === 'b') && ` · ${t.split}`}
                          {!ask.key && !ask.owes && t.kind === 'contribution' && ` · from ${who(t.contributor)}`}
                          {t.description && t.payee && t.description !== t.payee && ` · ${t.description}`}
                        </span>
                      </span>
                      {t.manual && <span className="tag">Typed in</span>}
                      {t.not_counted && <span className="tag">Not counted</span>}
                      {t.pending && <span className="tag">Pending</span>}
                      {!t.manual && ask.key && (
                        <select className="small for-month" aria-label="Counts for month" value={here}
                          title={t.moved ? `Paid ${shortDate(t.posted)}, counted for ${monthName(here)}` : 'Which month this bill is for'}
                          onChange={(e) => pin(t, e.target.value)}>
                          <option value={prev}>For {MONTHS[Number(prev.slice(5)) - 1].slice(0, 3)}</option>
                          <option value={here}>For {MONTHS[ask.month - 1].slice(0, 3)}</option>
                          <option value={next}>For {MONTHS[Number(next.slice(5)) - 1].slice(0, 3)}</option>
                        </select>
                      )}
                      {isShare && person ? (() => {
                        const p = partOf(t, person)
                        const mine = p.only + p.shared / 2
                        return <span className={`num detail-amt${mine === 0 ? ' muted' : ''}`}>
                          {money(cents(mine))}<span className="small muted detail-of">of {money(t.amount)}</span>
                        </span>
                      })() : <span className="num detail-amt">{money(t.amount)}</span>}
                    </div>
                  ))}
                </div>}
          </>
        )}
        </div>
        {data && (
          <div className="receipt-stub">
            <div className="detail-foot">
              <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                <span className="receipt-label">{ask.owes ? 'Put in' : isShare ? 'Share' : 'Total'}</span>
                <span className="small muted">
                  {bank} from the bank{typed ? ` · ${typed} typed in` : ''}
                  {isShare && ` · ${money(data.total)} in bills`}
                </span>
              </span>
              <strong className="num receipt-total">
                {isShare && person ? money(shareTotal(txs.filter((t) => !t.not_counted), person))
                  : ask.owes ? money(cents(txs.reduce((n, t) => n + t.amount, 0))) : money(data.total)}
              </strong>
            </div>
            {ask.owes && (
              <div className="detail-math small">
                <span>Share</span><span className="num">{money(ask.owes.share)}</span>
                <span>Put in</span><span className="num">− {money(ask.owes.putIn)}</span>
                <strong>Still owes</strong><strong className="num">{money(ask.owes.owed)}</strong>
              </div>
            )}
            {ask.key && data.category_id && (() => {
              const bank = txs.filter((t) => !t.manual && t.amount > 0)
              const early = bank.filter((t) => Number(t.posted.slice(8)) <= 7 && !t.moved)
              const suggest = !data.early_days && bank.length >= 2 && early.length > 0
              return (
                <div className="early-box small">
                  {suggest && <div><strong>Two bills in one month?</strong> The one paid {shortDate(early[0].posted)} is probably last month's.</div>}
                  <label className="early-line">
                    <input type="checkbox" className="early-check" checked={!!data.early_days}
                      onChange={(e) => setEarly(e.target.checked ? Number(days) || 5 : 0)} />
                    {data.category_name} paid on the 1st through
                    <input type="number" className="early-days" min={1} max={15} value={days} aria-label="Last day"
                      onChange={(e) => setDays(e.target.value)}
                      onBlur={() => data.early_days && Number(days) !== data.early_days && setEarly(Number(days) || 5)} />
                    counts for the month before
                  </label>
                  {adjust && (
                    <div className="early-adjust">
                      You typed {adjust.count} adjustment{adjust.count === 1 ? '' : 's'} into {data.category_name} ({adjust.months.join(', ')}) to even out double months.
                      Those aren't needed now and would undercount.
                      <span style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                        <button className="btn small" onClick={clearAdjust}>Remove them</button>
                        <button className="btn plain small" onClick={() => setAdjust(null)}>Keep them</button>
                      </span>
                    </div>
                  )}
                  {note && <div className="muted">{note}</div>}
                </div>
              )
            })()}
            {ask.key && !isShare && !ask.owes && (
              <div className="early-box small lock-box">
                <label className="early-line">
                  <input type="checkbox" className="early-check" checked={!!data.locked}
                    onChange={(e) => setLocked(e.target.checked)} />
                  Use my own amount for {MONTHS[ask.month - 1]}
                </label>
                <div className="muted">
                  {data.locked
                    ? 'Bank syncs and imports no longer change this cell. Type in the cell to change the amount; untick to count the bank charges again (your typed amount is removed).'
                    : 'Keeps the amount shown now. Bank charges stay listed here but stop counting.'}
                </div>
              </div>
            )}
            <Link className="small" to={link} onClick={onClose}>Open these in Transactions →</Link>
          </div>
        )}
      </div>
    </div>
  )
}
