import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useApp } from '../App'
import { useLive } from '../live'
import { MONTHS } from '../format'
import SheetCheck from './SheetCheck'
import { Row, Grid, DetailAsk, fmt, parse } from './sheet/shared'
import { SheetRow } from './sheet/SheetRow'
import { CellDetails } from './sheet/CellDetails'

export default function Sheet() {
  const { people, categories } = useApp()
  const now = new Date()
  const [year, setYear] = useState(now.getFullYear())
  const [grid, setGrid] = useState<Grid | null>(null)
  const [extra, setExtra] = useState<Row[]>([])
  const [saving, setSaving] = useState(0)
  const [error, setError] = useState('')
  const [addCat, setAddCat] = useState('')
  const [addWho, setAddWho] = useState('a')
  const [detail, setDetail] = useState<DetailAsk | null>(null)
  const [checking, setChecking] = useState(false)
  const tableRef = useRef<HTMLTableElement>(null)

  const latest = useRef(0), inFlight = useRef(0), missed = useRef(false)  // so a slow refresh can't draw over what you just typed
  const order = useRef<string[]>([])  // rows stay where they were when you opened the year, instead of jumping as totals change
  const show = useCallback((g: Grid) => {
    order.current.push(...g.rows.map((r) => r.key).filter((k) => !order.current.includes(k)))
    g.rows.sort((a, b) => order.current.indexOf(a.key) - order.current.indexOf(b.key))
    setGrid(g)
    setExtra((ex) => ex.filter((r) => !g.rows.some((x) => x.key === r.key && x.months.some(Boolean))))
  }, [])
  const load = useCallback((background = false) => {
    if (inFlight.current) { missed.current = true; return }  // loads when the save is done
    const mine = ++latest.current
    api.get<Grid>('/api/house/grid', { year }, background).then((g) => { if (mine === latest.current) show(g) })
      .catch((e) => { if (!background) setError(e.message) })
  }, [year, show])
  useLive(useCallback((background: boolean) => load(background), [load]))
  useEffect(() => {  // open on this month: later in the year it's off to the right
    const th = tableRef.current?.querySelector<HTMLElement>('th.now'), box = tableRef.current?.parentElement
    if (th && box) box.scrollLeft = th.offsetLeft + th.offsetWidth - box.clientWidth
  }, [grid?.year])

  const save = async (row: Row, month: number, text: string): Promise<boolean> => {
    const value = parse(text)
    if (value === 'bad') {
      setError(`"${text}" isn't a number`)
      return false
    }
    const current = row.months[month - 1]?.total ?? null
    if (value === current) return true
    setError('')
    setSaving((s) => s + 1)
    const mine = ++latest.current
    inFlight.current++
    try {
      const g = await api.put<Grid>('/api/house/grid/cell', {
        year, month, category_id: row.category_id, split: row.split, contributor: row.contributor,
        amount: value === null ? null : value.toFixed(2),
      })
      if (mine === latest.current) show(g)
      return true
    } catch (e) {
      missed.current = true
      setError((e as Error).message)
      return false
    } finally {
      inFlight.current--
      setSaving((s) => s - 1)
      if (!inFlight.current && missed.current) { missed.current = false; load(true) }
    }
  }

  const moveFocus = (from: HTMLInputElement, dRow: number) => {
    const r = Number(from.dataset.r), c = from.dataset.c
    const next = tableRef.current?.querySelector<HTMLInputElement>(`input[data-r="${r + dRow}"][data-c="${c}"]`)
    next?.focus()
    next?.select()
  }

  const turn = (y: number) => { setYear(y); setExtra([]); order.current = [] }

  const addRow = () => {
    const cat = categories.find((c) => c.id === Number(addCat))
    if (!cat || !grid) return
    const key = `bill:${cat.id}:${addWho}:`
    if (grid.rows.some((r) => r.key === key) || extra.some((r) => r.key === key)) return
    setExtra([...extra, { key, kind: 'bill', category_id: cat.id, split: addWho, contributor: null,
      label: `${cat.name} · ${people[addWho as 'a' | 'b']}`, color: cat.color, editable: true,
      months: Array(12).fill(null), total: 0, average: null }])
  }

  if (!grid) return <div className="muted">{error || 'Loading…'}</div>
  const bills = [...grid.rows.filter((r) => r.kind === 'bill'), ...extra]
  const contribs = grid.rows.filter((r) => r.kind === 'contribution')
  const all = [...bills, ...contribs]
  const s = grid.summary
  const sum = (k: keyof Grid['summary'][number]) => s.reduce((t, m) => t + m[k], 0)
  const pa = grid.people.a, pb = grid.people.b
  const calcCell = (i: number, value: number, show: boolean, ask: Omit<DetailAsk, 'month'>) => (
    <td key={i} className="num">
      {show ? <button className="calc-link" onClick={() => setDetail({ month: i + 1, ...ask })}
        aria-label={`${ask.title}, ${MONTHS[i]}: see the transactions`}>{fmt(value)}</button> : ''}
    </td>
  )
  const openRow = (row: Row, month: number) => setDetail({
    month, key: row.key, title: row.label,
    category: row.category_id ? categories.find((c) => c.id === row.category_id)?.name ?? null : 'Uncategorized',
  })

  return (
    <>
      <div className="toolbar">
        <h1>Spreadsheet</h1>
        <div className="form">
          <span className="small muted">{saving > 0 ? 'Saving…' : 'Saved'}</span>
          <button className="btn small" onClick={() => setChecking((c) => !c)}>Check for double counts</button>
          <div className="pill-nav">
            <button aria-label="Previous year" onClick={() => turn(year - 1)}>‹</button>
            <span style={{ minWidth: 70 }}>{year}</span>
            <button aria-label="Next year" onClick={() => turn(year + 1)}>›</button>
          </div>
        </div>
      </div>
      <div className="small muted">
        Type in any cell and press Enter or Tab. Leave a cell empty (or type "-") for no bill; type 0 for a real zero.
        Cells with a <span className="dot" style={{ background: 'var(--blue)', borderRadius: 5, marginRight: 4 }} />
        include charges from the bank, pending ones too. Typing there keeps the bank charge and adds an adjustment.
        Click the dot, or any total, share or "still owes" amount, to see the transactions behind it.
      </div>
      {error && <div className="error">{error}</div>}
      {checking && <SheetCheck year={year} onChanged={load} onClose={() => setChecking(false)} />}

      <section className="glass card" style={{ padding: 0 }}>
        <div className="scroll" style={{ borderRadius: 'inherit' }}>
          <table ref={tableRef} className="sheet">
            <thead><tr><th className="sticky">Bill</th>{MONTHS.map((m, i) => <th key={m} className={'num' + (grid.year === now.getFullYear() && i === now.getMonth() ? ' now' : '')}>{m}</th>)}
              <th className="num">Total</th><th className="num">Avg</th></tr></thead>
            <tbody>
              {bills.map((r) => <SheetRow key={r.key} row={r} index={all.indexOf(r)} save={save} moveFocus={moveFocus} open={openRow} />)}
              <tr className="sum"><td className="sticky">Total</td>
                {s.map((m, i) => calcCell(i, m.total, !!m.total, { kind: 'bill', title: 'All bills' }))}
                <td className="num">{fmt(sum('total'))}</td><td /></tr>
              <tr className="calc"><td className="sticky">{pa}'s share</td>
                {s.map((m, i) => calcCell(i, m.share_a, !!m.share_a, { kind: 'bill', title: `${pa}'s share`, person: 'a',
                  note: `${pa}'s share is half of every 50/50 bill plus the bills marked "${pa} only".` }))}
                <td className="num">{fmt(sum('share_a'))}</td><td /></tr>
              <tr className="calc"><td className="sticky">{pb}'s share</td>
                {s.map((m, i) => calcCell(i, m.share_b, !!m.share_b, { kind: 'bill', title: `${pb}'s share`, person: 'b',
                  note: `${pb}'s share is half of every 50/50 bill plus the bills marked "${pb} only".` }))}
                <td className="num">{fmt(sum('share_b'))}</td><td /></tr>
              <tr className="section"><td className="sticky">Money put in</td><td colSpan={14} /></tr>
              {contribs.map((r) => <SheetRow key={r.key} row={r} index={all.indexOf(r)} save={save} moveFocus={moveFocus} open={openRow} />)}
              <tr className="sum"><td className="sticky">{pa} still owes</td>
                {s.map((m, i) => calcCell(i, m.owed_a, !!m.share_a, { kind: 'contribution', title: `${pa} still owes`, person: 'a',
                  owes: { share: m.share_a, putIn: m.put_in_a, owed: m.owed_a }, note: `Here's what ${pa} put in this month.` }))}
                <td className="num">{fmt(sum('owed_a'))}</td><td /></tr>
              <tr className="sum"><td className="sticky">{pb} still owes</td>
                {s.map((m, i) => calcCell(i, m.owed_b, !!m.share_b, { kind: 'contribution', title: `${pb} still owes`, person: 'b',
                  owes: { share: m.share_b, putIn: m.put_in_b, owed: m.owed_b }, note: `Here's what ${pb} put in this month.` }))}
                <td className="num">{fmt(sum('owed_b'))}</td><td /></tr>
            </tbody>
          </table>
        </div>
      </section>

      <div className="glass card">
        <div className="form">
        <label className="field">Add a row for one person<select value={addCat} onChange={(e) => setAddCat(e.target.value)}>
          <option value="">Choose a bill…</option>
          {categories.filter((c) => c.kind === 'expense').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label className="field">Paid only by<select value={addWho} onChange={(e) => setAddWho(e.target.value)}>
          <option value="a">{people.a}</option><option value="b">{people.b}</option></select></label>
        <button className="btn plain" onClick={addRow} disabled={!addCat}>Add row</button>
        </div>
        <span className="small muted">Need a new kind of bill? Add a category on Rules &amp; categories and it shows up here.</span>
      </div>
      {detail && <CellDetails year={year} ask={detail} people={grid.people} onClose={() => setDetail(null)} onChanged={load} />}
    </>
  )
}
