import { ChangeEvent, useEffect, useMemo, useState } from 'react'
import EraseImports from './EraseImports'
import { api } from '../api'
import { useApp } from '../App'
import { money, shortDate } from '../format'
import { Icon } from './Icons'

interface FileAccount {
  name: string; institution: string; type: string; count: number; first: string; last: string
  map: string; twin_of: string | null; new_rows: number
}
interface FileCategory { name: string; count: number; map: string }
interface Excluded { date: string; amount: number; description: string; account: string; status: 'bank' | 'existing' | 'twin' | 'ignored'; why: string }
interface Preview {
  preset: string | null; count: number; skipped: number; to_import: number; flip: boolean
  excluded: { bank: number; existing: number; twin: number; ignored: number }; excluded_rows: Excluded[]
  first: string | null; last: string | null; money_in: number; money_out: number
  sample: { date: string; amount: number; payee: string; category: string; account: string }[]
  file_categories: FileCategory[]; file_accounts: FileAccount[]; target: string
  categories: { id: number; name: string; kind: string }[]; accounts: { id: number; name: string; type: string }[]
}
interface Result {
  added: number; bank: number; existing: number; twin: number; ignored: number; skipped: number; from_file: number
  rule: number; history: number; ai: number; uncategorized: number; accounts: string[]
}

const monthYear = (d: string) => new Date(d + 'T12:00').toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
const WHY = { bank: 'Already from your bank', existing: 'Already in Fiscally Fit', twin: 'Listed twice in the file', ignored: 'Hidden in the source app' }

/** Bring in past transactions from a CSV. Every row is checked against what's already in Fiscally Fit first;
 *  matches are left out and listed so you can see exactly why. */
export default function CsvImport({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { reloadCategories, ai } = useApp()
  const [file, setFile] = useState<{ name: string; text: string } | null>(null)
  const [pv, setPv] = useState<Preview | null>(null)
  const [acctMap, setAcctMap] = useState<Record<string, string>>({})
  const [catMap, setCatMap] = useState<Record<string, string>>({})
  const [flip, setFlip] = useState<boolean | null>(null)
  const [includeIgnored, setIncludeIgnored] = useState(false)
  const [useAI, setUseAI] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [res, setRes] = useState<Result | null>(null)
  const [showSkipped, setShowSkipped] = useState<'' | Excluded['status']>('')

  const check = async (f = file, opts: { accounts?: Record<string, string>; flip?: boolean | null; ignored?: boolean } = {}) => {
    if (!f) return
    setBusy('Checking for duplicates…'); setError('')
    try {
      const p = await api.post<Preview>('/api/csv/preview', {
        text: f.text, filename: f.name, accounts: opts.accounts ?? (Object.keys(acctMap).length ? acctMap : undefined),
        flip: (opts.flip !== undefined ? opts.flip : flip) ?? undefined, include_ignored: opts.ignored ?? includeIgnored,
      })
      setPv(p)
      setAcctMap(Object.fromEntries(p.file_accounts.map((a) => [a.name, a.map])))
      setCatMap((old) => ({ ...Object.fromEntries(p.file_categories.map((c) => [c.name, c.map])), ...old }))
      if (flip === null) setFlip(p.flip)
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }

  const pickFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    if (f.size > 12_000_000) { setError('That file is over 12 MB'); return }
    const next = { name: f.name, text: await f.text() }
    setFile(next); setPv(null); setRes(null); setAcctMap({}); setCatMap({}); setFlip(null)
    check(next, { accounts: {}, flip: null })
  }

  const run = async () => {
    if (!file || !pv) return
    setBusy(`Importing ${pv.to_import.toLocaleString()} transactions…`); setError('')
    try {
      const r = await api.post<Result>('/api/csv/import', {
        text: file.text, filename: file.name, flip, target: pv.target, accounts: acctMap, categories: catMap,
        include_ignored: includeIgnored, use_ai: useAI,
      })
      setRes(r); setPv(null); reloadCategories(); onDone()
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }

  const skipped = useMemo(() => (pv?.excluded_rows || []).filter((x) => !showSkipped || x.status === showSkipped), [pv, showSkipped])
  const excludedTotal = pv ? pv.excluded.bank + pv.excluded.existing + pv.excluded.twin + pv.excluded.ignored : 0

  return (
    <section className="glass card smart-panel csv-panel">
      <div className="toolbar">
        <h2><Icon name="import" size={18} style={{ verticalAlign: -3, marginRight: 6, color: 'var(--blue)' }} />Import a CSV</h2>
        <button className="btn plain small" onClick={onClose}>Close</button>
      </div>

      {!res && <>
        <div className="small muted">Bank exports and Rocket Money, Mint, Monarch or Copilot exports all work. Every row is checked against what's
          already in Fiscally Fit, so anything SimpleFIN or an earlier import brought in is left out — importing the same file twice adds nothing.
          When your bank has a charge on the same account for the same amount within 3 days, the bank's version wins, even if it's worded differently.</div>
        <label className="btn plain file-pick">
          <input type="file" accept=".csv,text/csv,.txt" onChange={pickFile} />
          {file ? `Change file (${file.name})` : 'Choose CSV file'}
        </label>
        <EraseImports onErased={onDone} />
      </>}
      {busy && <div className="small muted">{busy}</div>}
      {error && <div className="error">{error}</div>}

      {pv && !busy && <>
        <div className="csv-stats">
          <div><b>{pv.count.toLocaleString()}</b><span>rows{pv.preset ? ` · ${pv.preset} export` : ''}</span></div>
          <div className="good"><b>{pv.to_import.toLocaleString()}</b><span>new — will import</span></div>
          <div><b>{excludedTotal.toLocaleString()}</b><span>left out as duplicates or hidden</span></div>
          <div><b>{pv.first ? `${monthYear(pv.first)} – ${monthYear(pv.last!)}` : '—'}</b><span>date range</span></div>
        </div>

        {excludedTotal > 0 && (
          <div className="csv-excluded">
            <div className="seg wrap" role="group" aria-label="Show what's left out">
              <button type="button" className={showSkipped === '' ? 'on' : ''} onClick={() => setShowSkipped('')}>All left out ({excludedTotal})</button>
              {(['bank', 'existing', 'twin', 'ignored'] as const).filter((k) => pv.excluded[k] > 0).map((k) => (
                <button key={k} type="button" className={showSkipped === k ? 'on' : ''} onClick={() => setShowSkipped(k)}>{WHY[k]} ({pv.excluded[k]})</button>
              ))}
            </div>
            <details>
              <summary className="small">See the rows that won't be imported</summary>
              <div className="list csv-rows">
                {skipped.map((x, i) => (
                  <div key={i} className="item">
                    <span className="smart-who"><b>{x.description}</b><span className="small muted">{shortDate(x.date)} · {x.account} · {x.why}</span></span>
                    <span className={'amt' + (x.amount > 0 ? ' in' : '')}>{x.amount > 0 ? '+' : ''}{money(x.amount)}</span>
                  </div>
                ))}
                {pv.excluded_rows.length >= 300 && <div className="small muted">Showing the first 300.</div>}
              </div>
            </details>
            {pv.excluded.ignored > 0 && (
              <label className="check small"><input type="checkbox" checked={includeIgnored}
                onChange={(e) => { setIncludeIgnored(e.target.checked); check(file, { ignored: e.target.checked }) }} />
                Import the {pv.excluded.ignored} rows you'd hidden in {pv.preset || 'the other app'} anyway</label>
            )}
          </div>
        )}

        <h3>Accounts</h3>
        <div className="small muted">Match each account in the file to one in Fiscally Fit so duplicates are checked against it, or let it make a new one.</div>
        <div className="list">
          {pv.file_accounts.map((a) => (
            <div key={a.name} className="item csv-map">
              <span className="smart-who"><b>{a.name}</b>
                <span className="small muted">{[a.institution, `${a.count} rows`, `${a.new_rows} new`].filter(Boolean).join(' · ')}{a.twin_of ? ` · same account as ${a.twin_of}` : ''}</span></span>
              <select aria-label={`Fiscally Fit account for ${a.name}`} value={acctMap[a.name] || a.map}
                onChange={(e) => { const m = { ...acctMap, [a.name]: e.target.value }; setAcctMap(m); check(file, { accounts: m }) }}>
                <option value={a.map.startsWith('new:') ? a.map : `new:${a.name}`}>New account: {a.map.startsWith('new:') ? a.map.slice(4) : a.name}</option>
                {pv.accounts.map((x) => <option key={x.id} value={`acct:${x.id}`}>{x.name}</option>)}
              </select>
            </div>
          ))}
          {pv.file_accounts.length === 0 && <div className="small muted">No account column — everything goes to <b>{pv.target.replace(/^new:/, '')}</b>.</div>}
        </div>

        {pv.file_categories.length > 0 && <>
          <h3>Categories</h3>
          <div className="small muted">Your categories from the file are kept and teach Fiscally Fit how you sort each place.
            “Let Fiscally Fit sort” runs your rules and past choices{ai?.ready?.categorize ? ', then the AI,' : ''} on those rows.</div>
          <div className="list">
            {pv.file_categories.map((c) => (
              <div key={c.name} className="item csv-map">
                <span className="smart-who"><b>{c.name}</b><span className="small muted">{c.count} rows</span></span>
                <select aria-label={`Fiscally Fit category for ${c.name}`} value={catMap[c.name] || c.map}
                  onChange={(e) => setCatMap({ ...catMap, [c.name]: e.target.value })}>
                  <option value="auto">Let Fiscally Fit sort</option>
                  <option value={`new:${c.name}`}>New category: {c.name}</option>
                  {pv.categories.map((x) => <option key={x.id} value={`cat:${x.id}`}>{x.name}</option>)}
                </select>
              </div>
            ))}
          </div>
        </>}

        <h3>Check the signs</h3>
        <div className="list">
          {pv.sample.slice(0, 4).map((x, i) => (
            <div key={i} className="item"><span className="smart-who"><b>{x.payee}</b><span className="small muted">{shortDate(x.date)} · {x.account || pv.target.replace(/^new:/, '')}{x.category ? ` · ${x.category}` : ''}</span></span>
              <span className={'amt' + (x.amount > 0 ? ' in' : '')}>{x.amount > 0 ? '+' : ''}{money(x.amount)}</span></div>
          ))}
        </div>
        <label className="check small"><input type="checkbox" checked={!!flip} onChange={(e) => { setFlip(e.target.checked); check(file, { flip: e.target.checked }) }} />
          Purchases are positive in this file (flip signs){pv.preset && pv.flip ? ` — usual for ${pv.preset}` : ''}</label>
        {ai?.ready?.categorize && <label className="check small"><input type="checkbox" checked={useAI} onChange={(e) => setUseAI(e.target.checked)} />
          Use the AI for rows with no category (up to 400)</label>}

        <DoubleCheck body={{ text: file!.text, filename: file!.name, flip, target: pv.target, accounts: acctMap, include_ignored: includeIgnored }} />

        <div className="form">
          <button className="btn" onClick={run} disabled={pv.to_import === 0}>
            {pv.to_import === 0 ? 'Nothing new to import' : `Import ${pv.to_import.toLocaleString()} new transactions`}</button>
          <span className="small muted">In {money(pv.money_in)} · out {money(Math.abs(pv.money_out))}</span>
        </div>
      </>}

      {res && (
        <div className="csv-done">
          <div className="good"><b>Imported {res.added.toLocaleString()} transactions</b> into {res.accounts.join(', ')}.</div>
          <div className="small">Left out {(res.bank + res.existing + res.twin + res.ignored).toLocaleString()}: {res.bank ? `${res.bank} already synced from your bank (SimpleFIN), ` : ''}{res.existing} already in Fiscally Fit
            {res.twin ? `, ${res.twin} listed twice` : ''}{res.ignored ? `, ${res.ignored} hidden in the source app` : ''}.</div>
          <div className="small">Categories: {res.from_file.toLocaleString()} from the file, {res.rule + res.history} from your rules and history
            {res.ai ? `, ${res.ai} by AI` : ''}{res.uncategorized ? `, ${res.uncategorized} still to sort` : ''}.</div>
          <div className="small muted">New accounts start with a $0 balance — set the real balance on the Accounts page.</div>
          <div className="form"><button className="btn plain" onClick={() => { setRes(null); setFile(null) }}>Import another file</button>
            <button className="btn" onClick={onClose}>Done</button></div>
        </div>
      )}
    </section>
  )
}


interface CheckMonth { into: string; month: string; file_rows: number; file_total: number; already_rows: number; already_total: number
  matched_rows: number; add_rows: number; add_total: number; after_total: number; flag: string }

/** Compare the file with what's already here, month by month per account, before importing. */
function DoubleCheck({ body }: { body: Record<string, unknown> }) {
  const [data, setData] = useState<{ summary: Record<string, number>; months: CheckMonth[] } | null>(null)
  const [all, setAll] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const key = JSON.stringify([body.target, body.accounts, body.flip, body.include_ignored])
  useEffect(() => { setData(null) }, [key])
  const run = async () => {
    setBusy(true); setError('')
    try { setData(await api.post('/api/csv/check', body)) } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }
  const download = async (kind: 'rows' | 'months') => {
    try {
      const r = await fetch('/api/csv/check', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...body, download: kind }) })
      if (!r.ok) throw new Error(`Couldn't make the file (${r.status})`)
      const url = URL.createObjectURL(await r.blob())
      const a = document.createElement('a'); a.href = url; a.download = kind === 'rows' ? 'import-check-by-row.csv' : 'import-check-by-month.csv'
      a.click(); setTimeout(() => URL.revokeObjectURL(url), 2000)
    } catch (e) { setError((e as Error).message) }
  }
  const flagged = data?.months.filter((m) => m.flag) ?? []
  const shown = all ? data?.months ?? [] : flagged
  return (
    <div className="double-check">
      <div className="toolbar"><b>Double-check against what's already here</b>
        <button className="btn plain small" onClick={run} disabled={busy}>{busy ? 'Comparing…' : data ? 'Compare again' : 'Compare'}</button></div>
      <div className="small muted">Compares every row and every month with the transactions already in Fiscally Fit, before anything is imported.</div>
      {data && <>
        <div className="small">
          {data.summary.new} to add · {data.summary.bank} already from your bank · {data.summary.existing} already imported
          {data.summary.twin ? ` · ${data.summary.twin} listed twice in the file` : ''}{data.summary.ignored ? ` · ${data.summary.ignored} ignored` : ''}.{' '}
          {flagged.length ? <b className="neg">{flagged.length} month{flagged.length === 1 ? '' : 's'} to look at.</b> : <span className="pos">No months look double-counted.</span>}
        </div>
        {(shown.length > 0) && <div className="table-scroll"><table className="table small">
          <thead><tr><th>Account</th><th>Month</th><th className="num">In file</th><th className="num">Already here</th><th className="num">To add</th><th className="num">After import</th><th>Check</th></tr></thead>
          <tbody>{shown.map((m) => <tr key={m.into + m.month} className={m.flag ? 'flagged' : ''}>
            <td>{m.into}</td><td>{m.month}</td>
            <td className="num">{m.file_rows} · {money(m.file_total)}</td>
            <td className="num">{m.already_rows} · {money(m.already_total)}</td>
            <td className="num">{m.add_rows} · {money(m.add_total)}</td>
            <td className="num">{money(m.after_total)}</td>
            <td>{m.flag || 'OK'}</td></tr>)}</tbody>
        </table></div>}
        <div className="form">
          <label className="check small"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Show every month ({data.months.length})</label>
          <button className="btn plain small" onClick={() => download('rows')}>Download row-by-row check</button>
          <button className="btn plain small" onClick={() => download('months')}>Download month-by-month check</button>
        </div>
      </>}
      {error && <div className="error small">{error}</div>}
    </div>
  )
}
