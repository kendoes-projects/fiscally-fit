import { useEffect, useMemo, useState } from 'react'
import { api, Tx } from '../api'
import { useApp } from '../App'
import { iso, money } from '../format'
import { CategoryBadge } from './Icons'
import { pairTransfers } from '../pairs'

interface Group {
  category_id: number | null; name: string; color: string | null; kind: string | null; group: string | null
  count: number; net: number; money_out: number; money_in: number; last: string | null
}

type Range = 'month' | 'last' | '3m' | 'year' | 'lastyear' | 'all'
const RANGES: [Range, string][] = [['month', 'This month'], ['last', 'Last month'], ['3m', 'Last 3 months'], ['year', 'This year'],
  ['lastyear', 'Last year'], ['all', 'All time']]

function rangeDates(r: Range): { start?: string; end?: string } {
  const now = new Date(), y = now.getFullYear(), m = now.getMonth()
  switch (r) {
    case 'month': return { start: iso(new Date(y, m, 1)), end: iso(new Date(y, m + 1, 0)) }
    case 'last': return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) }
    case '3m': return { start: iso(new Date(y, m - 2, 1)), end: iso(new Date(y, m + 1, 0)) }
    case 'year': return { start: `${y}-01-01`, end: `${y}-12-31` }
    case 'lastyear': return { start: `${y - 1}-01-01`, end: `${y - 1}-12-31` }
    default: return {}
  }
}

const day = (s: string) => new Date(s + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

/** Every category with its total; open one to see each transaction in it (and move any to another category). */
export default function ByCategory({ q }: { q: string }) {
  const { book, categories } = useApp()
  const [range, setRange] = useState<Range>(() => (localStorage.getItem('ledger.catRange') as Range) || 'month')
  const [groups, setGroups] = useState<Group[] | null>(null)
  const [open, setOpen] = useState<Record<string, Tx[] | 'loading'>>({})
  const [error, setError] = useState('')
  const dates = useMemo(() => rangeDates(range), [range])
  const cats = categories.filter((c) => c.book === book)

  const load = () => {
    api.get<{ groups: Group[] }>('/api/transactions/by-category', { book, ...dates, q: q || undefined })
      .then((r) => { setGroups(r.groups); setError('') }).catch((e) => setError((e as Error).message))
  }
  useEffect(() => { load(); setOpen({}) }, [book, range, q]) // eslint-disable-line react-hooks/exhaustive-deps

  const key = (g: Group) => String(g.category_id ?? 'none')
  const fetchTx = async (g: Group) => {
    const r = await api.get<{ items: Tx[] }>('/api/transactions', {
      book, ...dates, q: q || undefined, limit: 1000,
      ...(g.category_id ? { category_id: g.category_id } : { uncategorized: true }),
    })
    return r.items
  }
  const toggle = async (g: Group) => {
    const k = key(g)
    if (open[k]) { const { [k]: _, ...rest } = open; setOpen(rest); return }
    setOpen({ ...open, [k]: 'loading' })
    try { const items = await fetchTx(g); setOpen((o) => ({ ...o, [k]: items })) } catch (e) { setError((e as Error).message) }
  }
  const move = async (t: Tx, g: Group, to: string) => {
    if (!to) return
    await api.patch(`/api/transactions/${t.id}`, { category_id: Number(to) })
    setOpen((o) => ({ ...o, [key(g)]: (o[key(g)] as Tx[]).filter((x) => x.id !== t.id) }))
    load()
  }
  const setR = (r: Range) => { setRange(r); localStorage.setItem('ledger.catRange', r) }
  const expandAll = async () => {
    if (!groups) return
    const all = Object.fromEntries(await Promise.all(groups.map(async (g) => [key(g), await fetchTx(g)] as const)))
    setOpen(all)
  }

  const spent = (groups || []).filter((g) => g.kind !== 'transfer' && g.net < 0).reduce((a, g) => a - g.net, 0)

  return (
    <>
      <div className="seg wrap" role="group" aria-label="Date range">
        {RANGES.map(([r, label]) => <button key={r} type="button" className={range === r ? 'on' : ''} onClick={() => setR(r)}>{label}</button>)}
      </div>
      {error && <div className="error">{error}</div>}
      {groups && groups.length === 0 && <section className="glass"><div className="empty">No transactions in this range.</div></section>}
      {groups && groups.length > 0 && (
        <div className="small muted bycat-head">
          {groups.reduce((a, g) => a + g.count, 0).toLocaleString()} transactions in {groups.length} categories
          {q ? ` matching “${q}”` : ''}
          {' · '}<a href="#" onClick={(e) => { e.preventDefault(); Object.keys(open).length ? setOpen({}) : expandAll() }}>
            {Object.keys(open).length ? 'collapse all' : 'expand all'}</a>
        </div>
      )}
      <section className="glass bycat">
        {groups?.map((g) => {
          const k = key(g), items = open[k]
          const share = g.net < 0 && spent > 0 && g.kind !== 'transfer' ? Math.round((-g.net / spent) * 100) : null
          return (
            <div key={k} className={'bycat-group' + (items ? ' open' : '')}>
              <button type="button" className="bycat-row" onClick={() => toggle(g)} aria-expanded={!!items}>
                <span className="chev" aria-hidden>{items ? '▾' : '▸'}</span>
                <CategoryBadge name={g.category_id ? g.name : undefined} color={g.color ?? undefined} />
                <span className="bycat-name"><b>{g.name}</b>
                  <span className="small muted">{g.kind === 'transfer' ? 'money moved between your accounts · ' : ''}{g.count} transaction{g.count === 1 ? '' : 's'}{share !== null ? ` · ${share}% of spending` : ''}
                    {g.money_in > 0 && g.money_out > 0 ? ` · in ${money(g.money_in)}, out ${money(g.money_out)}` : ''}</span></span>
                {share !== null && <span className="bycat-bar" aria-hidden><i style={{ width: `${share}%`, background: g.color || 'var(--blue)' }} /></span>}
                <span className={'amt' + (g.net > 0 ? ' in' : '')}>{g.net > 0 ? '+' : ''}{money(g.net)}</span>
              </button>
              {items === 'loading' && <div className="small muted bycat-loading">Loading…</div>}
              {Array.isArray(items) && (
                <div className="bycat-items">
                  {pairTransfers(items, () => g.kind === 'transfer').map((r) => r.kind === 'pair' ? (
                    <div className="tx tx-pair" key={`p${r.out.id}`}>
                      <div className="date">{day(r.out.posted)}</div>
                      <div className="who">
                        <div className="name">Moved {money(-r.out.amount)} <span className="tag" title="The same money shows up once in each account; shown here as one move">2 sides</span></div>
                        <div className="raw">{r.out.account} → {r.in.account}</div>
                      </div>
                      <div className="ctl" />
                      <div className="amt muted">{money(-r.out.amount)}</div>
                    </div>
                  ) : ((t) => (
                    <div className="tx" key={t.id}>
                      <div className="date">{day(t.posted)}</div>
                      <div className="who">
                        <div className="name">{t.payee} {t.pending && <span className="tag">pending</span>}</div>
                        <div className="raw">{[t.description, t.account].filter(Boolean).join(" · ")}</div>
                      </div>
                      <div className="ctl">
                        <select aria-label={`Move ${t.payee} to`} value="" onChange={(e) => move(t, g, e.target.value)}>
                          <option value="">Move to…</option>
                          {cats.filter((c) => c.id !== g.category_id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                        </select>
                      </div>
                      <div className={'amt' + (t.amount > 0 ? ' in' : '')}>{t.amount > 0 ? '+' : ''}{money(t.amount)}</div>
                    </div>
                  ))(r.t))}
                  {items.length >= 1000 && <div className="small muted">Showing the latest 1,000 — pick a shorter range to see the rest.</div>}
                </div>
              )}
            </div>
          )
        })}
      </section>
    </>
  )
}
