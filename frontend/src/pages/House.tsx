import { FormEvent, useCallback, useState } from 'react'
import { api, HouseMonth, HouseYear } from '../api'
import { useApp } from '../App'
import { Trend } from '../components/Charts'
import { money, MONTHS } from '../format'
import { useLive } from '../live'

interface Preview {
  months: { month: string; total: number; share_a: number; share_b: number; credit_a: number; credit_b: number }[]
  skipped: { row: string; reason: string }[]; excluded_future_months: string[]; entries: number; imported?: number
}

export default function House() {
  const { people } = useApp()
  const now = new Date()
  const [ym, setYm] = useState({ y: now.getFullYear(), m: now.getMonth() + 1 })
  const [month, setMonth] = useState<HouseMonth | null>(null)
  const [year, setYear] = useState<HouseYear | null>(null)
  const [trendCat, setTrendCat] = useState('Electric')

  const load = useCallback((background = false, current: () => boolean = () => true) => {
    api.get<HouseMonth>('/api/house/month', { year: ym.y, month: ym.m }, background).then((m) => { if (current()) setMonth(m) }).catch(() => {})
    api.get<HouseYear>('/api/house/year', { year: ym.y }, background).then((y) => { if (current()) setYear(y) }).catch(() => {})
  }, [ym])
  useLive(load)

  const move = (d: number) => {
    const date = new Date(ym.y, ym.m - 1 + d, 1)
    setYm({ y: date.getFullYear(), m: date.getMonth() + 1 })
  }
  const trendRow = year?.rows.find((r) => r.category === trendCat)
  const trendData = MONTHS.map((label, i) => ({ label, value: trendRow?.months[i] ?? null }))

  return (
    <>
      <div className="toolbar">
        <h1>Settle up &amp; bills</h1>
        <div className="pill-nav">
          <button aria-label="Previous month" onClick={() => move(-1)}>‹</button>
          <span>{MONTHS[ym.m - 1]} {ym.y}</span>
          <button aria-label="Next month" onClick={() => move(1)}>›</button>
        </div>
      </div>

      {month && (
        <section className="glass card">
          <div className="toolbar"><h2>Settle up · {MONTHS[ym.m - 1]}</h2>
            <span className="muted small">Shared bills split 50/50, plus anything marked for one person. Resets each month.</span></div>
          <div className="split2">
            {(['a', 'b'] as const).map((p) => (
              <div className="sub-card" key={p}>
                <div style={{ fontWeight: 600 }}>{people[p]}</div>
                <div className="line"><span className="muted">Share</span><span>{money(month.share[p])}</span></div>
                <div className="line"><span className="muted">Put in</span><span>{money(month.contributed[p])}</span></div>
                <div className="line" style={{ fontWeight: 600 }}>
                  <span>{month.owed[p] >= 0 ? 'Still owes' : 'Put in extra'}</span><span>{money(Math.abs(month.owed[p]))}</span></div>
              </div>
            ))}
          </div>
          {month.contributed.unassigned > 0 && (
            <div className="small up">{money(month.contributed.unassigned)} deposited this month isn't tagged to a person yet — set "From whom?" on the Transactions page.</div>
          )}
        </section>
      )}

      {month && (
        <section className="glass card">
          <div className="toolbar"><h2>Bills this month</h2><span style={{ fontWeight: 700 }}>{money(month.total)}</span></div>
          {month.bills.length === 0 ? <div className="empty">No house bills recorded for this month.</div> : (
            <div className="scroll"><table>
              <thead><tr><th>Bill</th><th className="num">Amount</th><th>Split</th><th className="num">{people.a}</th><th className="num">{people.b}</th><th className="num">Year avg</th></tr></thead>
              <tbody>{month.bills.map((b) => (
                <tr key={b.name}><td><span className="dot" style={{ background: b.color }} />{b.name}</td><td className="num">{money(b.amount)}</td>
                  <td>{b.split}</td><td className="num">{b.a ? money(b.a) : '—'}</td><td className="num">{b.b ? money(b.b) : '—'}</td>
                  <td className="num">{money(b.year_avg)}</td></tr>
              ))}</tbody>
            </table></div>
          )}
        </section>
      )}

      {year && year.rows.length > 0 && (
        <section className="glass card">
          <div className="toolbar"><h2>{trendCat} by month · {ym.y}</h2>
            <select aria-label="Bill to chart" value={trendCat} onChange={(e) => setTrendCat(e.target.value)}>
              {year.rows.map((r) => <option key={r.category}>{r.category}</option>)}</select></div>
          {trendRow && <div className="muted small">Average {money(trendRow.average)} · total {money(trendRow.total)}</div>}
          <Trend data={trendData} lines={[{ key: 'value', name: trendCat, color: 'var(--chart-in)' }]} height={220} />
        </section>
      )}

      {year && year.rows.length > 0 && (
        <section className="glass card">
          <div className="toolbar"><h2>{ym.y} by bill</h2>
            <span className="small muted">{people.a} {money(year.person_totals.a)} · {people.b} {money(year.person_totals.b)} · total {money(year.total)}</span></div>
          <div className="scroll"><table>
            <thead><tr><th>Bill</th>{MONTHS.map((m) => <th key={m} className="num">{m}</th>)}<th className="num">Total</th><th className="num">Avg</th></tr></thead>
            <tbody>
              {year.rows.map((r) => (
                <tr key={r.category}><td>{r.category}</td>
                  {r.months.map((v, i) => <td key={i} className="num">{v === null ? <span className="muted">–</span> : money(v)}</td>)}
                  <td className="num">{money(r.total)}</td><td className="num">{money(r.average)}</td></tr>
              ))}
              <tr style={{ fontWeight: 600 }}><td>Total</td>
                {year.month_totals.map((v, i) => <td key={i} className="num">{v === null ? '' : money(v)}</td>)}
                <td className="num">{money(year.total)}</td><td /></tr>
            </tbody>
          </table></div>
        </section>
      )}

      <Importer onDone={() => load()} />
    </>
  )
}

function Importer({ onDone }: { onDone: () => void }) {
  const now = new Date()
  const [file, setFile] = useState<File | null>(null)
  const [startYear, setStartYear] = useState(String(now.getFullYear()))
  const [startMonth, setStartMonth] = useState('1')
  const [through, setThrough] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [error, setError] = useState('')
  const { people } = useApp()

  const send = async (commit: boolean) => {
    if (!file) return
    setError('')
    const fd = new FormData()
    fd.append('file', file)
    fd.append('start_year', startYear)
    fd.append('start_month', startMonth)
    fd.append('through', through)
    fd.append('commit', String(commit))
    try {
      const r = await api.post<Preview>('/api/house/import', fd)
      setPreview(r)
      if (commit) onDone()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); send(false) }

  return (
    <form className="glass card" onSubmit={submit}>
      <h2>Import your spreadsheet</h2>
      <p className="muted small" style={{ margin: 0 }}>
        Export the bills sheet as CSV (one row per bill, one column per month). Totals and per-person rows are recalculated, not copied.
        Importing again replaces the earlier import. Use "Import through" to stop before the month the joint account's synced data starts, so nothing is counted twice.
      </p>
      <div className="form">
        <label className="field">CSV file<input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required /></label>
        <label className="field">First column is<select value={startMonth} onChange={(e) => setStartMonth(e.target.value)}>
          {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></label>
        <label className="field">of year<input type="number" value={startYear} onChange={(e) => setStartYear(e.target.value)} style={{ width: 100 }} /></label>
        <label className="field">Import through<input type="month" value={through} onChange={(e) => setThrough(e.target.value)} /></label>
        <button className="btn plain" disabled={!file}>Preview</button>
      </div>
      {error && <div className="error">{error}</div>}
      {preview && (
        <>
          <div className="scroll"><table>
            <thead><tr><th>Month</th><th className="num">Total</th><th className="num">{people.a}</th><th className="num">{people.b}</th><th className="num">Put in ({people.a} / {people.b})</th></tr></thead>
            <tbody>{preview.months.map((m) => (
              <tr key={m.month}><td>{m.month}</td><td className="num">{money(m.total)}</td><td className="num">{money(m.share_a)}</td>
                <td className="num">{money(m.share_b)}</td><td className="num">{m.credit_a || m.credit_b ? `${money(m.credit_a)} / ${money(m.credit_b)}` : '—'}</td></tr>
            ))}</tbody>
          </table></div>
          <div className="small muted">
            {preview.entries} entries.
            {preview.excluded_future_months.length > 0 && ` Skipping later months: ${preview.excluded_future_months.map((d) => d.slice(0, 7)).join(', ')}.`}
            {' '}Rows not imported: {preview.skipped.map((s) => s.row).join(', ') || 'none'}.
          </div>
          {preview.imported !== undefined
            ? <div className="good small">Imported {preview.imported} entries.</div>
            : <button type="button" className="btn" onClick={() => send(true)}>Import these {preview.entries} entries</button>}
        </>
      )}
    </form>
  )
}
