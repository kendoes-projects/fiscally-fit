import { useEffect, useState } from 'react'
import { api, BudgetT } from '../api'
import { money, money0, MONTHS } from '../format'

interface Hist { months: { month: string; current: boolean }[]; budgets: { id: number; category_id: number | null; cells: { limit: number; spent: number; current: boolean }[] }[] }


/** How much room is left across all the category budgets, and where it is. */
interface Move { id: number; from_id: number; to_id: number; from: string; to: string; amount: number }
interface Suggest { from_id: number; from: string; to_id: number; to: string; amount: number }

export default function BreathingRoom({ rows, book, onChanged }: { rows: BudgetT[]; book: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const [moves, setMoves] = useState<{ moves: Move[]; suggested: Suggest[] }>({ moves: [], suggested: [] })
  const [manual, setManual] = useState<{ from: string; to: string; amount: string } | null>(null)
  const [msg, setMsg] = useState('')
  useEffect(() => { api.get<{ moves: Move[]; suggested: Suggest[] }>('/api/budgets/moves', { book }).then(setMoves).catch(() => {}) }, [book, rows])
  const doMove = async (list: { from_id: number; to_id: number; amount: number }[], label: string) => {
    setMsg('')
    try {
      for (const m of list) await api.post('/api/budgets/move', m)
      setMsg(label); onChanged()
    } catch (e) { setMsg((e as Error).message); onChanged() }
  }
  const undo = async (m: Move) => { await api.del(`/api/budgets/move/${m.id}`).catch(() => {}); setMsg(`Put ${money0(m.amount)} back in ${m.from}.`); onChanged() }
  const [last, setLast] = useState<{ label: string; spare: number } | null>(null)
  useEffect(() => {
    api.get<Hist>('/api/budgets/history', { book, months: 2 }).then((h) => {
      const past = h.months.map((m, i) => ({ m, i })).filter((x) => !x.m.current)
      if (!past.length) return
      const i = past[past.length - 1].i
      const spare = h.budgets.filter((b) => b.category_id !== null)
        .reduce((n, b) => n + (b.cells[i]?.limit ? b.cells[i].limit - Math.max(0, b.cells[i].spent) : 0), 0)
      setLast({ label: MONTHS[Number(h.months[i].month.slice(5)) - 1], spare })
    }).catch(() => {})
  }, [book, rows])

  const cats = rows.filter((r) => r.category_id !== null && r.amount > 0)
  if (!cats.length) return null
  const items = cats.map((r) => {
    const end = Math.max(r.likely?.projected ?? r.projected, r.spent)
    const high = Math.max(r.likely?.high ?? end, end)
    return { r, leftNow: r.amount - r.spent, endLeft: r.amount - Math.max(end, r.spent), safe: Math.max(0, r.amount - Math.max(high, r.spent)) }
  }).sort((a, b) => b.endLeft - a.endLeft)
  const budgeted = cats.reduce((n, r) => n + r.amount, 0)
  const leftNow = items.reduce((n, x) => n + x.leftNow, 0)
  const room = items.reduce((n, x) => n + x.endLeft, 0)
  const safe = items.reduce((n, x) => n + x.safe, 0)
  const spare = items.filter((x) => x.endLeft >= 1)
  const tight = items.filter((x) => x.endLeft < 1).sort((a, b) => a.endLeft - b.endLeft)
  const daysLeft = cats[0].days_left
  const maxAbs = Math.max(1, ...items.map((x) => Math.abs(x.endLeft)))

  return (
    <section className="glass card room">
      <div className="room-top">
        <div>
          <div className="small muted">{room >= 0 ? 'Breathing room this month' : 'Breathing room this month — none yet'}</div>
          <div className={`room-big ${room >= 0 ? 'pos' : 'neg'}`}>{room >= 0 ? money0(room) : `−${money0(-room)}`}</div>
          <div className="small muted">
            {room >= 0 ? 'likely left over' : 'likely short'} at month end across {cats.length} budgets · {money0(Math.max(0, leftNow))} of {money0(budgeted)} unspent right now
          </div>
        </div>
        <div className="room-stats">
          <div><div className="small muted">Safe to move</div><strong className="pos">{money0(safe)}</strong>
            <div className="small muted">even if spending runs high</div></div>
          <div><div className="small muted">Likely over</div><strong className={tight.length ? 'neg' : ''}>{tight.length ? money0(-tight.reduce((n, x) => n + x.endLeft, 0)) : '$0'}</strong>
            <div className="small muted">{tight.length ? `in ${tight.length} budget${tight.length === 1 ? '' : 's'}` : 'nothing heading over'}</div></div>
          {last && <div><div className="small muted">{last.label} ended with</div><strong className={last.spare >= 0 ? 'pos' : 'neg'}>
            {last.spare >= 0 ? money0(last.spare) : `−${money0(-last.spare)}`}</strong><div className="small muted">to spare</div></div>}
        </div>
      </div>
      <div className="small muted">
        {daysLeft >= 20 ? "It's early in the month, so this leans on what you usually spend — it firms up as the month goes on. " : ''}
        "Safe to move" only counts budgets that stay under even in a pricey month.
      </div>
      <button className="btn plain small" style={{ alignSelf: 'flex-start' }} onClick={() => setOpen(!open)}>
        {open ? 'Hide' : `Where the room is (${spare.length} with money left${tight.length ? `, ${tight.length} tight` : ''})`}
      </button>
      {msg && <div className="small">{msg}</div>}
      {moves.moves.length > 0 && (
        <div className="small room-moves">
          <strong>Moved this month:</strong>{' '}
          {moves.moves.map((m) => (
            <span key={m.id} className="room-move">{money0(m.amount)} {m.from} → {m.to}
              <button className="btn plain small" onClick={() => undo(m)}>Undo</button></span>
          ))}
          <span className="muted"> Moves only last this month; next month both budgets go back to normal.</span>
        </div>
      )}
      {open && (
        <div className="room-list">
          {[...spare, ...tight].map(({ r, endLeft, leftNow: ln, safe: sf }) => (
            <div key={r.id} className="room-row">
              <span className="dot" style={{ background: r.color }} />
              <span className="room-name">{r.name}</span>
              <span className="room-bar">
                <span className={endLeft >= 0 ? 'room-fill pos-bg' : 'room-fill neg-bg'} style={{ width: `${Math.abs(endLeft) / maxAbs * 100}%` }} />
              </span>
              <span className={`num ${endLeft >= 0 ? 'pos' : 'neg'}`} style={{ minWidth: 92, textAlign: 'right' }}>
                {endLeft >= 0 ? `${money0(endLeft)} spare` : `${money0(-endLeft)} over`}</span>
              <span className="small muted num" style={{ minWidth: 150, textAlign: 'right' }}>
                {money(ln)} left now{sf > 0 ? ` · ${money0(sf)} safe` : ''}</span>
              {(() => {
                const cover = moves.suggested.filter((m) => m.to_id === r.id)
                if (endLeft >= 0 || !cover.length) return <span style={{ minWidth: 92 }} />
                const total = cover.reduce((n, m) => n + m.amount, 0)
                return <button className="btn small" style={{ minWidth: 92 }} title={cover.map((m) => `${money0(m.amount)} from ${m.from}`).join(', ')}
                  onClick={() => doMove(cover, `Moved ${money0(total)} into ${r.name} for this month (${cover.map((m) => m.from).join(', ')}).`)}>
                  Cover {money0(total)}</button>
              })()}
            </div>
          ))}
          {manual ? (
            <form className="form room-form" onSubmit={(e) => { e.preventDefault(); if (manual.from && manual.to && Number(manual.amount) > 0) { doMove([{ from_id: Number(manual.from), to_id: Number(manual.to), amount: Number(manual.amount) }], `Moved ${money0(Number(manual.amount))} for this month.`); setManual(null) } }}>
              Move $<input type="number" min="1" step="1" value={manual.amount} onChange={(e) => setManual({ ...manual, amount: e.target.value })} aria-label="Amount" style={{ width: 90 }} />
              from <select value={manual.from} onChange={(e) => setManual({ ...manual, from: e.target.value })} aria-label="From budget">
                <option value="">pick…</option>{cats.map((c) => <option key={c.id} value={c.id}>{c.name} ({money0(c.amount - Math.max(0, c.spent))} left)</option>)}</select>
              to <select value={manual.to} onChange={(e) => setManual({ ...manual, to: e.target.value })} aria-label="To budget">
                <option value="">pick…</option>{cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
              <button className="btn small">Move for this month</button>
              <button type="button" className="btn plain small" onClick={() => setManual(null)}>Cancel</button>
            </form>
          ) : <button className="btn plain small" style={{ alignSelf: 'flex-start' }} onClick={() => setManual({ from: '', to: '', amount: '' })}>Move money between budgets…</button>}
        </div>
      )}
    </section>
  )
}
