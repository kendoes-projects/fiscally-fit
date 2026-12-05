import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../App'
import { money, money0, shortDate } from '../format'

interface Fix { payee: string; kind?: 'category' | 'money'; from: string; to: string; reason: string; count: number; amount: number; applied: boolean; changed?: number; example: string; rule?: string }
interface Report {
  summary: string; model: string; made: string; months: number | null; auto_transfers?: number
  trends: { title: string; detail: string; kind: 'up' | 'down' | 'steady' | 'note' }[]
  data_issues: { title: string; detail: string }[]
  fixes: Fix[]
  opportunities: { title: string; detail: string; monthly: number }[]
  stats: { count: number; start: string; end: string; months: number; uncategorized: number; sources: Record<string, number>; gaps: string[]; mixed_payees: number }
}
interface State { report: Report | null; cloud: boolean; model: string; stats: { count: number; start?: string; months?: number; uncategorized?: number; sources?: Record<string, number>; mixed_payees?: number } }

const SRC: Record<string, string> = { moved: 'moved from Personal', csv: 'CSV imports', simplefin: 'bank sync', manual: 'added by hand', ledger: 'spreadsheet' }
const ARROW = { up: '↑', down: '↓', steady: '→', note: '•' }
const monthYear = (d: string) => new Date(d + 'T12:00').toLocaleDateString(undefined, { month: 'short', year: 'numeric' })

/** The bigger model's final pass over everything already sorted. Only runs when you press the button. */
export default function FullReview() {
  const { book } = useApp()
  const [st, setSt] = useState<State | null>(null)
  const [range, setRange] = useState<string>('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { setSt(null); api.get<State>('/api/full-review', { book }).then(setSt).catch((e) => setError((e as Error).message)) }, [book])

  const run = async () => {
    setBusy(`Reading your history with ${st?.model}… this can take a minute.`); setError('')
    try { const r = await api.post<Report>(`/api/full-review?book=${book}`, { months: range ? Number(range) : null }); setSt((s) => s && { ...s, report: r }) }
    catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  const fix = async (i: number, undo = false, ids?: number[]) => {
    setError('')
    try {
      const r = await api.post<Report>(`/api/full-review/fix/${i}${undo ? '/undo' : ''}?book=${book}`, undo || !ids ? undefined : { ids })
      setSt((s) => s && { ...s, report: r })
    } catch (e) { setError((e as Error).message) }
  }

  if (!st) return <><h1>Full review</h1>{error ? <div className="error">{error}</div> : <div className="muted">Loading…</div>}</>
  const r = st.report
  const s = st.stats
  return (
    <>
      <div className="toolbar"><h1>Full review</h1></div>
      <section className="glass card">
        <div className="small muted">
          A final check of everything that's already sorted on {book === 'house' ? 'the House side (shared with both of you)' : 'your Personal side'}
          {s.count ? <> — {s.count.toLocaleString()} transactions since {s.start ? monthYear(s.start) : '…'}
            {s.sources ? ` (${Object.entries(s.sources).map(([k, v]) => `${v.toLocaleString()} from ${SRC[k] || k}`).join(', ')})` : ''}</> : ''}.
          The bigger model looks for trends, gaps in the data and payees filed in the wrong or more than one category, then suggests
          fixes you can apply one at a time, including a check that card payments and transfers aren't counted as spending. It reads monthly totals and your top places, not every transaction, so it stays quick and cheap.
          It only runs when you press the button.
        </div>
        {!st.cloud ? (
          <div className="small up">Set up the bigger model in <Link to="/settings">Settings → AI</Link> first.</div>
        ) : (
          <div className="form">
            <label className="field">Look at
              <select value={range} onChange={(e) => setRange(e.target.value)}>
                <option value="">Everything</option><option value="24">Last 2 years</option><option value="12">Last 12 months</option><option value="6">Last 6 months</option>
              </select></label>
            <button className="btn smart" onClick={run} disabled={!!busy}>{busy ? 'Reviewing…' : r ? 'Run it again' : `Review with ${st.model}`}</button>
          </div>
        )}
        {busy && <div className="small muted">{busy}</div>}
        {error && <div className="error">{error}</div>}
      </section>

      {r && !busy && <>
        <section className="glass card">
          <div className="toolbar"><h2>The big picture</h2>
            <span className="small muted">{r.model} · {new Date(r.made).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}
              · {r.stats.count.toLocaleString()} transactions, {r.stats.months} months</span></div>
          <p className="review-summary">{r.summary}</p>
          <div className="csv-stats">
            <div><b>{r.stats.months}</b><span>months of data</span></div>
            <div><b>{r.stats.uncategorized}</b><span>still uncategorized{r.stats.uncategorized ? <> · <Link to="/review">sort them</Link></> : ''}</span></div>
            <div><b>{r.stats.mixed_payees}</b><span>places filed under more than one category</span></div>
            <div><b>{r.stats.gaps.length}</b><span>months with no data{r.stats.gaps.length ? `: ${r.stats.gaps.slice(0, 4).join(', ')}${r.stats.gaps.length > 4 ? '…' : ''}` : ''}</span></div>
          </div>
        </section>

        {r.auto_transfers ? (
          <div className="glass banner info"><span>Before the review, Fiscally Fit filed {r.auto_transfers} card payment{r.auto_transfers === 1 ? '' : 's'} and transfer{r.auto_transfers === 1 ? '' : 's'} on its own so they no longer count as spending.</span></div>
        ) : null}
        {[['money', 'Card payments & transfers', 'paid-off cards and moves between your accounts shouldn\'t count as spending; payments to cards Fiscally Fit can\'t see should'],
          ['category', 'Suggested fixes', 'each one changes every matching transaction · undo any time']].map(([kind, title, note]) => {
          const list = r.fixes.map((f, i) => ({ f, i })).filter(({ f }) => (f.kind ?? 'category') === kind)
          if (!list.length) return null
          return (
            <section key={kind} className="glass card">
              <div className="toolbar"><h2>{title}</h2><span className="small muted">{note}</span></div>
              <div className="list">
                {list.map(({ f, i }) => <FixRow key={`${book}-${r.made}-${i}`} f={f} i={i} book={book} onApply={(ids) => fix(i, false, ids)} onUndo={() => fix(i, true)}
                  onRule={async () => { try { const x = await api.post<Report>(`/api/full-review/fix/${i}/rule?book=${book}`); setSt((s) => s && { ...s, report: x }) } catch (e) { setError((e as Error).message) } }} />)}
              </div>
            </section>
          )
        })}

        <div className="row">
          <section className="glass card">
            <h2>Trends</h2>
            <div className="list">
              {r.trends.map((t, i) => (
                <div key={i} className="item review-trend"><span className={`trend-mark ${t.kind}`} aria-hidden>{ARROW[t.kind] || '•'}</span>
                  <span className="smart-who"><b>{t.title}</b><span className="small muted">{t.detail}</span></span></div>
              ))}
            </div>
          </section>
          <section className="glass card">
            <h2>Ways to save</h2>
            <div className="list">
              {r.opportunities.map((o, i) => (
                <div key={i} className="item"><span className="smart-who"><b>{o.title}</b><span className="small muted">{o.detail}</span></span>
                  {o.monthly > 0 && <span className="good" style={{ whiteSpace: 'nowrap' }}>{money(o.monthly)}/mo</span>}</div>
              ))}
              {r.opportunities.length === 0 && <div className="small muted">Nothing stood out.</div>}
            </div>
          </section>
        </div>

        {r.data_issues.length > 0 && (
          <section className="glass card">
            <h2>Things to check in the data</h2>
            <div className="list">
              {r.data_issues.map((d, i) => <div key={i} className="item"><span className="smart-who"><b>{d.title}</b><span className="small muted">{d.detail}</span></span></div>)}
            </div>
            <div className="small muted">Doubled-up rows can be cleared on <Link to="/duplicates">Duplicates</Link>; gaps can be filled with <Link to="/transactions">Import CSV</Link>.</div>
          </section>
        )}
      </>}
    </>
  )
}

interface FixTx { id: number; date: string; description: string; payee: string; amount: number; account: string; category: string | null; source: string; already: boolean }

function FixRow({ f, i, book, onApply, onUndo, onRule }: { f: Fix; i: number; book: string; onApply: (ids?: number[]) => void; onUndo: () => void; onRule: () => void }) {
  const [rows, setRows] = useState<FixTx[] | null>(null)
  const [open, setOpen] = useState(false)
  const [off, setOff] = useState<Set<number>>(new Set())
  const [error, setError] = useState('')
  const toggle = async () => {
    if (open) { setOpen(false); return }
    setOpen(true)
    try { setRows(await api.get<FixTx[]>(`/api/full-review/fix/${i}/transactions?book=${book}`)) } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { if (open) api.get<FixTx[]>(`/api/full-review/fix/${i}/transactions?book=${book}`).then(setRows).catch(() => {}) }, [f.applied]) // eslint-disable-line react-hooks/exhaustive-deps
  const todo = (rows || []).filter((t) => !t.already)
  const picked = todo.filter((t) => !off.has(t.id))
  const flip = (id: number) => setOff((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n })
  return (
    <div className={'item review-fix' + (f.applied ? ' done' : '')}>
      <div className="fix-main">
        <span className="smart-who">
          <b>{f.example || f.payee}</b>
          <span className="small">{f.from === 'any' ? 'All' : `${f.from} →`} {f.count} transaction{f.count === 1 ? '' : 's'} ({money0(Math.abs(f.amount))}) → <b>{f.to}</b></span>
          <span className="small muted">{f.reason}</span>
        </span>
        <div className="form">
          <button className="btn plain small" onClick={toggle} aria-expanded={open}>{open ? 'Hide transactions' : 'Show transactions'}</button>
          {f.applied
            ? <><span className="small good">Changed {f.changed ?? f.count}</span><button className="btn plain small" onClick={onUndo}>Undo</button>
                {f.rule ? <span className="small good">✓ Always: “{f.rule}” → {f.to}</span>
                  : <button className="btn small" onClick={onRule} title="Makes a rule, so new transactions from this place are sorted this way too">Always do this</button>}</>
            : <button className="btn small" disabled={open && rows !== null && picked.length === 0}
                onClick={() => onApply(open && rows && off.size ? picked.map((t) => t.id) : undefined)}>
                {open && rows && off.size ? `Apply to ${picked.length}` : 'Apply'}</button>}
        </div>
      </div>
      {open && (
        <div className="fix-rows">
          {error && <div className="error">{error}</div>}
          {!rows && !error && <div className="small muted">Loading…</div>}
          {rows && rows.length === 0 && <div className="small muted">No matching transactions any more.</div>}
          {rows && !f.applied && todo.length > 0 && <div className="small muted">Untick any that should stay where they are. Only ticked ones move to {f.to}.</div>}
          {rows && f.applied && <div className="small muted">These were moved to {f.to}. Undo puts each back in its old category.</div>}
          {rows?.map((t) => (
            <label key={t.id} className={'fix-tx' + (t.already ? ' muted' : '')}>
              {!f.applied && <input type="checkbox" checked={!t.already && !off.has(t.id)} disabled={t.already} onChange={() => flip(t.id)} />}
              <span className="fix-date small">{shortDate(t.date)} {t.date.slice(0, 4)}</span>
              <span className="fix-desc"><span>{t.payee || t.description}</span>
                <span className="small muted">{t.description} · {t.account} · {t.source === 'simplefin' ? 'bank' : t.source}</span></span>
              <span className="small fix-cat">{t.already ? `already ${f.to}` : f.applied ? f.to : (t.category || 'Uncategorized')}</span>
              <span className={'fix-amt' + (t.amount > 0 ? ' good' : '')}>{t.amount > 0 ? '+' : ''}{money(t.amount)}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  )
}
