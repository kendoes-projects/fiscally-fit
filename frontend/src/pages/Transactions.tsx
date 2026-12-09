import PhoneMenu from '../components/PhoneMenu'
import { Fragment, FormEvent, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Account, api, Tx } from '../api'
import { useApp } from '../App'
import SmartSort, { SmartSortButton } from '../components/SmartSort'
import CsvImport from '../components/CsvImport'
import ByCategory from '../components/ByCategory'
import MoveToHouse, { MoveResult } from '../components/MoveToHouse'
import MoveToPersonal from '../components/MoveToPersonal'
import SplitEditor from '../components/SplitEditor'
import { pairTransfers } from '../pairs'
import HouseFinder from '../components/HouseFinder'
import { CategoryBadge, Icon } from '../components/Icons'
import { iso, money, shortDate } from '../format'

interface Page { total: number; uncategorized: number; items: Tx[] }
const PAGE = 100

export default function Transactions() {
  const { book, categories, people, ai, reloadCategories, me } = useApp()
  const [suggestions, setSuggestions] = useState<Record<number, { category_id: number; category: string }>>({})
  const [smart, setSmart] = useState(false)
  const [importing, setImporting] = useState(false)
  const [view, setViewState] = useState<'list' | 'category'>(() =>
    localStorage.getItem('ledger.txView') === 'category' && !new URLSearchParams(window.location.search).toString() ? 'category' : 'list')
  const setView = (v: 'list' | 'category') => { setViewState(v); localStorage.setItem('ledger.txView', v); if (v === 'category') setParams({}) }
  const [suggesting, setSuggesting] = useState(false)
  const [params, setParams] = useSearchParams()
  const [data, setData] = useState<Page | null>(null)
  const [bothSides, setBothSides] = useState(() => localStorage.getItem('ledger.bothSides') === '1')
  const [splitting, setSplitting] = useState<number | null>(null)
  const [q, setQ] = useState(() => params.get('q') || '')
  const [offset, setOffset] = useState(0)
  const [rulePrompt, setRulePrompt] = useState<{ pattern: string; categoryId: number; category: string; split?: string } | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [adding, setAdding] = useState(() => params.get('add') === '1')
  const [picking, setPicking] = useState(false)
  const [finding, setFinding] = useState(false)
  const [offer, setOffer] = useState<(MoveResult & { split: string; made: string[] }) | null>(null)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [selectingAll, setSelectingAll] = useState(false)
  const [accounts, setAccounts] = useState<Account[]>([])
  useEffect(() => { api.get<Account[]>('/api/accounts').then(setAccounts).catch(() => setAccounts([])) }, [book])
  useEffect(() => { setPicking(false); setPicked(new Set()) }, [book])

  const uncategorized = params.get('uncategorized') === '1'
  const catName = params.get('category')
  const start = params.get('start') || undefined
  const end = params.get('end') || undefined
  const accountId = params.get('account') ? Number(params.get('account')) : undefined
  const setParam = (k: string, v?: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n); setOffset(0) }
  const catId = useMemo(() => categories.find((c) => c.name === catName)?.id, [categories, catName])

  const load = useCallback(() => {
    const filterUncat = uncategorized || catName === 'Uncategorized'
    api.get<Page>('/api/transactions', {
      book, q, limit: PAGE, offset, start, end, account_id: accountId,
      uncategorized: filterUncat || undefined,
      category_id: !filterUncat && catId ? catId : undefined,
    }).then(setData).catch((e) => setError(e.message))
  }, [book, q, offset, start, end, uncategorized, catName, catId, accountId])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])

  const update = async (tx: Tx, patch: Record<string, unknown>) => {
    setError('')
    try {
      const updated = await api.patch<Tx>(`/api/transactions/${tx.id}`, patch)
      setData((d) => d && { ...d, items: d.items.map((t) => (t.id === tx.id ? updated : t)) })
      return updated
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const pickCategory = async (tx: Tx, value: string) => {
    if (value === '__new') {
      const name = prompt('New category name')
      if (!name?.trim()) return
      try {
        const c = await api.post<{ id: number }>('/api/categories', { book, name: name.trim(), kind: tx.amount > 0 ? 'income' : 'expense', color: '#0091FF' })
        reloadCategories()
        value = String(c.id)
      } catch (e) { setError((e as Error).message); return }
    }
    if (!value) {
      await update(tx, { clear_category: true })
      return
    }
    const id = Number(value)
    const updated = await update(tx, { category_id: id })
    const cat = categories.find((c) => c.id === id) ?? (updated?.category ? { name: updated.category } : undefined)
    if (updated && cat) setRulePrompt({ pattern: tx.payee, categoryId: id, category: cat.name, split: book === 'house' ? tx.split : undefined })
  }

  const saveRule = async () => {
    if (!rulePrompt) return
    try {
      const r = await api.post<{ applied: number }>('/api/rules', {
        book, pattern: rulePrompt.pattern, category_id: rulePrompt.categoryId,
        split: rulePrompt.split && rulePrompt.split !== 'shared' ? rulePrompt.split : undefined,
      })
      setNote(`Rule saved. It also sorted ${r.applied} other transaction${r.applied === 1 ? '' : 's'}.`)
      setRulePrompt(null)
      load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const suggest = async () => {
    setSuggesting(true); setError(''); setNote('')
    try {
      const r = await api.post<{ transaction_id: number; category_id: number; category: string }[]>(`/api/ai/suggest?book=${book}`)
      setSuggestions(Object.fromEntries(r.map((x) => [x.transaction_id, x])))
      setNote(r.length ? `${r.length} suggestion${r.length > 1 ? 's' : ''} — click one to use it.` : 'No confident suggestions this time.')
      if (r.length && !uncategorized) setParams({ uncategorized: '1' })
    } catch (e) { setError((e as Error).message) } finally { setSuggesting(false) }
  }

  const clearFilters = () => setParams({})
  const filtered = uncategorized || catName || start || accountId
  const filterQuery = () => {
    const filterUncat = uncategorized || catName === 'Uncategorized'
    return { book, q, start, end, account_id: accountId, uncategorized: filterUncat || undefined, category_id: !filterUncat && catId ? catId : undefined }
  }
  const selectAll = async () => {
    setSelectingAll(true)
    try {
      const ids = new Set(picked)
      for (let off = 0; off < 20000; off += 1000) {
        const r = await api.get<Page>('/api/transactions', { ...filterQuery(), limit: 1000, offset: off })
        r.items.filter((t) => !t.moved).forEach((t) => ids.add(t.id))
        if (r.items.length < 1000) break
      }
      setPicked(ids)
    } catch (e) { setError((e as Error).message) } finally { setSelectingAll(false) }
  }
  const togglePick = (id: number) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const moveBack = async (t: Tx) => {
    try { await api.post('/api/move-to-house/undo', { ids: [t.id] }); setNote(`Moved ${t.payee} back to Personal.`); load() }
    catch (e) { setError((e as Error).message) }
  }
  const moveBackToHouse = async (t: Tx) => {
    try { await api.post('/api/move-to-personal/undo', { ids: [t.id] }); setNote(`Moved ${t.payee} back to House.`); load() }
    catch (e) { setError((e as Error).message) }
  }

  return (
    <>
      <div className="toolbar">
        <h1>Transactions</h1>
        <div className="seg" role="group" aria-label="View">
          <button type="button" className={view === 'list' ? 'on' : ''} onClick={() => setView('list')}>List</button>
          <button type="button" className={view === 'category' ? 'on' : ''} onClick={() => setView('category')}>By category</button>
        </div>
        <div className="form">
          <input type="search" placeholder="Search merchant, note…" aria-label="Search" value={q}
            onChange={(e) => { setQ(e.target.value); setOffset(0) }} style={{ width: 240 }} />
          {view === 'list' && <select aria-label="Show category" value={uncategorized ? 'Uncategorized' : catName || ''} style={{ width: 190 }}
            onChange={(e) => { setOffset(0); const v = e.target.value; const next: Record<string, string> = {}
              if (v) next.category = v
              if (start) { next.start = start; if (end) next.end = end }
              setParams(next) }}>
            <option value="">All categories</option>
            <option value="Uncategorized">Uncategorized</option>
            {categories.filter((c) => c.book === book).sort((a, b) => a.name.localeCompare(b.name))
              .map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
          </select>}
          <button className={'btn ' + (uncategorized ? '' : 'plain')}
            onClick={() => setParams(uncategorized ? {} : { uncategorized: '1' })}>
            {data ? `${data.uncategorized} to categorize` : 'To categorize'}
          </button>
          {view === 'list' && <select aria-label="Show account" value={accountId ?? ''} style={{ width: 190 }} onChange={(e) => setParam('account', e.target.value)}>
            <option value="">All accounts</option>
            {accounts.filter((a) => a.book === book).map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>}
          <PhoneMenu label="Actions">
            {ai?.ready?.categorize && data && data.uncategorized > 0 && (
              <button className="btn plain" onClick={suggest} disabled={suggesting}>{suggesting ? 'Thinking…' : 'Suggest categories'}</button>
            )}
            <SmartSortButton onOpen={() => setSmart(true)} />
            {view === 'list' && me?.house_access && (
              <button className={'btn ' + (picking ? '' : 'plain')} onClick={() => { setPicking(!picking); setPicked(new Set()) }}>
                {picking ? 'Done moving' : book === 'house' ? 'Move to Personal' : 'Move to House'}</button>)}
            <button className="btn plain" onClick={() => setImporting(!importing)}>{importing ? 'Close import' : 'Import CSV'}</button>
            <button className={'btn ' + (adding ? 'plain' : 'dashed')} onClick={() => setAdding(!adding)}>{adding ? 'Close' : '+ Add'}</button>
          </PhoneMenu>
        </div>
      </div>
      {smart && <SmartSort onClose={() => setSmart(false)} onApplied={load} />}
      {importing && <CsvImport onClose={() => setImporting(false)} onDone={load} />}
      {picking && view === 'list' && book === 'house' && <>
        <div className="small muted">Tick the House transactions that were really just yours (say, something you bought for yourself on the
          joint card), or narrow it down with the dates below and select them all. They move to your Personal side and drop out of House
          totals and settle-up. A bank sync won't bring them back, and each one can be moved back.</div>
        <div className="form move-dates">
          <label className="small">From <input type="date" value={start || ''} onChange={(e) => setParam('start', e.target.value)} /></label>
          <label className="small">To <input type="date" value={end || ''} onChange={(e) => setParam('end', e.target.value)} /></label>
        </div>
        <MoveToPersonal ids={[...picked]} total={data?.total ?? 0} onSelectAll={selectAll} selectingAll={selectingAll}
          onClear={() => setPicked(new Set())} onDone={(m) => { setNote(m); setPicked(new Set()); setPicking(false); load() }} />
      </>}
      {picking && view === 'list' && book === 'personal' && <>
        <div className="small muted">Tick the transactions that were really House costs, or narrow it down with the account and dates below and
          select them all. They move to the House side with the split you pick and drop out of your Personal totals. A bank sync won't bring them back.</div>
        <div className="form move-dates">
          <label className="small">From <input type="date" value={start || ''} onChange={(e) => setParam('start', e.target.value)} /></label>
          <label className="small">To <input type="date" value={end || ''} onChange={(e) => setParam('end', e.target.value)} /></label>
          <button className="btn smart" onClick={() => setFinding(!finding)}><Icon name="ask" size={16} /> {finding ? 'Hide suggestions' : 'Find House costs for me'}</button>
        </div>
        {finding && <HouseFinder start={start} end={end} onClose={() => setFinding(false)}
          onDone={(m, r) => { setNote(m); setFinding(false); setPicking(false); if (r?.places?.length) setOffer({ ...r, split: 'shared', made: [] }); load() }} />}
        <MoveToHouse ids={[...picked]} total={data?.total ?? 0} onSelectAll={selectAll} selectingAll={selectingAll}
          onClear={() => setPicked(new Set())} onDone={(m, r, sp) => { setNote(m); setPicked(new Set()); setPicking(false); if (r?.places?.length) setOffer({ ...r, split: sp || 'shared', made: [] }); load() }} />
      </>}
      {offer && (
        <section className="glass card rule-offer">
          <div className="toolbar"><b>Always move these to House?</b><button className="btn plain small" onClick={() => setOffer(null)}>No thanks</button></div>
          <div className="small muted">New charges from these places will go straight to {offer.account} when your bank syncs. Change or remove it any time in Rules &amp; categories.</div>
          <div className="form">
            {offer.places.map((p) => offer.made.includes(p.name)
              ? <span key={p.name} className="small good">✓ {p.name}</span>
              : <button key={p.name} className="btn plain small" onClick={async () => {
                  try {
                    await api.post('/api/rules/quick', { book: 'personal', pattern: p.name, house: { account: offer.account_ref, split: offer.split } })
                    setOffer((o) => o && { ...o, made: [...o.made, p.name] })
                  } catch (e) { setError((e as Error).message) }
                }}>Always move {p.name}</button>)}
          </div>
        </section>
      )}
      {filtered && (
        <div className="small muted">
          Showing {uncategorized ? 'uncategorized' : catName ? `"${catName}"` : ''}{accountId ? ` in ${accounts.find((a) => a.id === accountId)?.label ?? 'one account'}` : ''} {start ? `from ${shortDate(start)} to ${shortDate(end || start)}` : ''}
          {' · '}<a href="#" onClick={(e) => { e.preventDefault(); clearFilters() }}>show all</a>
        </div>
      )}
      {adding && <AddTx onDone={() => { setAdding(false); load() }} />}
      {rulePrompt && (
        <div className="glass banner info" role="status">
          <span>Always categorize <b>
            <input value={rulePrompt.pattern} aria-label="Text to match"
              onChange={(e) => setRulePrompt({ ...rulePrompt, pattern: e.target.value })} style={{ minHeight: 32, width: 200 }} />
          </b> as <b>{rulePrompt.category}</b>?</span>
          <span className="form">
            <button className="btn" onClick={saveRule}>Make it a rule</button>
            <button className="btn plain" onClick={() => setRulePrompt(null)}>Just this one</button>
          </span>
        </div>
      )}
      {note && <div className="small good">{note}</div>}
      {error && <div className="error">{error}</div>}

      {view === 'category' ? <ByCategory q={q} /> : <>
      <section className="glass" style={{ padding: '6px 0' }}>
        {data && data.items.length === 0 && <div className="empty">No transactions here yet.</div>}
        {data && data.items.length > 0 && (
          <div className="small muted" style={{ padding: '2px 16px 6px', display: 'flex', gap: 8, alignItems: 'center' }}>
            <label className="sts-check"><input type="checkbox" checked={bothSides}
              onChange={(e) => { setBothSides(e.target.checked); try { localStorage.setItem('ledger.bothSides', e.target.checked ? '1' : '0') } catch { /* ignore */ } }} />
              Show both sides of moves between my accounts</label>
          </div>
        )}
        {(() => {
          const kindOf = (t: Tx) => categories.find((c) => c.id === t.category_id)?.kind
          const rows = bothSides || !data ? (data?.items ?? []) : pairTransfers(data.items, (t) => kindOf(t) === 'transfer')
            .map((r) => (r.kind === 'pair' ? { ...r.out, _pairWith: r.in.account } : r.t)) as (Tx & { _pairWith?: string | null })[]
          return rows
        })().map((t) => (<Fragment key={t.id}>
          <div className={'tx' + (picking ? ' pickable' : '') + (picked.has(t.id) ? ' picked' : '')} key={t.id}
            onClick={picking ? (e) => { if (!(e.target as HTMLElement).closest('select, button, a, input')) togglePick(t.id) } : undefined}>
            {picking && <input type="checkbox" aria-label={`Move ${t.payee}`} checked={picked.has(t.id)} onChange={() => togglePick(t.id)} />}
            <div className="date">{shortDate(t.posted)}</div>
            {(() => { const c = categories.find((x) => x.id === t.category_id); return <CategoryBadge name={c?.name} color={c?.color} /> })()}
            <div className="who">
              <div className="name">{t.payee} {t.pending && <span className="tag">pending</span>}
                {t.moved && <span className="tag">from Personal</span>}
                {t.has_parts && <span className="tag" title="Split into parts: the parts count, this doesn't">split</span>}
                {t.parent_id && <span className="tag">part of a split</span>}
                {(t as Tx & { _pairWith?: string })._pairWith && <span className="tag" title="The matching deposit is hidden: it's the same money arriving in your other account">→ {(t as Tx & { _pairWith?: string })._pairWith}</span>}
                {t.receipt_wanted && <Link to={`/receipts?tx=${t.id}`} className="tag tag-warn">receipt?</Link>}</div>
              <div className="raw">{t.description} · {t.account}</div>
            </div>
            <div className="ctl">
              {t.moved && book === 'house' && <button className="btn plain small" onClick={() => moveBack(t)} title="Put this back on your Personal side">Move back</button>}
              {t.moved_from_house && book === 'personal' && <button className="btn plain small" onClick={() => moveBackToHouse(t)} title="Put this back on the House side">Move back</button>}
              {!t.category_id && suggestions[t.id] && (
                <button className="suggest" title="Suggested by local AI"
                  onClick={() => { pickCategory(t, String(suggestions[t.id].category_id)); setSuggestions(({ [t.id]: _, ...rest }) => rest) }}>
                  Use “{suggestions[t.id].category}”
                </button>
              )}
              {!t.parent_id && !t.pending && <button className="btn plain small" title="Split into parts with different categories"
                onClick={() => setSplitting(splitting === t.id ? null : t.id)}>{t.has_parts ? 'Edit split' : 'Split'}</button>}
              <select aria-label="Category" value={t.category_id ?? ''} disabled={!!t.has_parts} onChange={(e) => pickCategory(t, e.target.value)}
                style={!t.category_id ? { borderColor: 'rgba(255,146,48,0.6)' } : undefined}>
                <option value="">Needs a category</option>
                {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                <option value="__new">+ New category…</option>
              </select>
              {book === 'house' && t.amount < 0 && (
                <select aria-label="Split" value={t.split} onChange={(e) => update(t, { split: e.target.value })}>
                  <option value="shared">50/50</option>
                  <option value="a">{people.a} only</option>
                  <option value="b">{people.b} only</option>
                </select>
              )}
              {book === 'house' && t.amount > 0 && (
                <select aria-label="Who put this in" value={t.contributor ?? ''}
                  onChange={(e) => update(t, e.target.value ? { contributor: e.target.value } : { clear_contributor: true })}>
                  <option value="">From whom?</option>
                  <option value="a">From {people.a}</option>
                  <option value="b">From {people.b}</option>
                </select>
              )}
            </div>
            <div className={'amt' + (t.amount > 0 ? ' in' : '') + (t.has_parts ? ' muted' : '')}>{t.amount > 0 ? '+' : ''}{money(t.amount)}</div>
          </div>
          {splitting === t.id && <SplitEditor txId={t.id} categories={categories} onDone={() => { setSplitting(null); load() }} />}
        </Fragment>))}
      </section>
      {data && data.total > PAGE && (
        <div className="toolbar">
          <button className="btn plain" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</button>
          <span className="muted small">{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <button className="btn plain" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Older</button>
        </div>
      )}
      </>}
    </>
  )
}

function AddTx({ onDone }: { onDone: () => void }) {
  const { book, categories, people } = useApp()
  const [accounts, setAccounts] = useState<Account[]>([])
  const [form, setForm] = useState({ account_id: '', posted: iso(new Date()), amount: '', out: true, description: '', category_id: '', split: 'shared' })
  const [error, setError] = useState('')
  useEffect(() => {
    api.get<Account[]>('/api/accounts').then((a) => {
      const mine = a.filter((x) => x.book === book)
      setAccounts(mine)
      if (mine[0]) setForm((f) => ({ ...f, account_id: String(mine[0].id) }))
    })
  }, [book])
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const amt = Math.abs(Number(form.amount))
    try {
      await api.post('/api/transactions', {
        account_id: Number(form.account_id), posted: form.posted, amount: form.out ? -amt : amt,
        description: form.description, category_id: form.category_id ? Number(form.category_id) : null, split: form.split,
      })
      onDone()
    } catch (err) {
      setError((err as Error).message)
    }
  }
  if (!accounts.length) return <div className="glass card small muted">Add or assign an account to this book first (Accounts page).</div>
  return (
    <form className="glass card form" onSubmit={submit}>
      <label className="field">Account<select value={form.account_id} onChange={(e) => setForm({ ...form, account_id: e.target.value })}>
        {accounts.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}</select></label>
      <label className="field">Date<input type="date" value={form.posted} onChange={(e) => setForm({ ...form, posted: e.target.value })} required /></label>
      <label className="field">Description<input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required /></label>
      <label className="field">Amount<input type="number" step="0.01" min="0" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} required style={{ width: 120 }} /></label>
      <label className="field">Direction<select value={form.out ? 'out' : 'in'} onChange={(e) => setForm({ ...form, out: e.target.value === 'out' })}>
        <option value="out">Money out</option><option value="in">Money in</option></select></label>
      <label className="field">Category<select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
        <option value="">—</option>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      {book === 'house' && <label className="field">Split<select value={form.split} onChange={(e) => setForm({ ...form, split: e.target.value })}>
        <option value="shared">50/50</option><option value="a">{people.a} only</option><option value="b">{people.b} only</option></select></label>}
      <button className="btn">Add</button>
      {error && <div className="error">{error}</div>}
    </form>
  )
}
