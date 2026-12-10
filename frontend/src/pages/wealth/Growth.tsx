import { ChangeEvent, FormEvent, Fragment, useEffect, useState } from 'react'
import { api } from '../../api'
import { Trend } from '../../components/Charts'
import { money0 } from '../../format'

/** Growth & returns: money put in vs what it's worth, and how much of that is growth, for any stretch of time. */

interface Sum {
  start_value: number; put_in: number; taken_out: number; end_value: number; gain: number
  return_pct: number | null; annual_pct: number | null; growth_share_pct: number | null; since: string; partial: boolean
}
interface Row extends Sum { key: string; name: string }
interface Acct extends Sum { id: number; name: string; institution: string | null; tax_label: string; kind: string
  asset_class: string | null; asset_mix: Record<string, number> | null; holds: string }
interface Year extends Sum { year: number; to_date: boolean }
interface Report {
  period: string; periods: Record<string, string>; start: string; end: string; first: string | null
  total: Sum | null; accounts: Acct[]; by_asset: Row[]; by_kind: Row[]; years: Year[]
  series: { label: string; value: number; invested: number; growth: number }[]; asset_classes: Record<string, string>
  holdings: { symbol: string | null; name: string; asset_class: string; account: string; value: number
    cost_basis: number | null; gain: number | null; share_pct: number | null; as_of: string }[]
}

const SHORT: Record<string, string> = { stocks: 'Stocks', bonds: 'Bonds', crypto: 'Crypto', cash: 'Cash', real_estate: 'Real estate', other: 'Other' }
const pct = (v: number | null | undefined, digits = 1) => (v == null ? '–' : `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}%`)
const signed = (v: number) => `${v >= 0 ? '+' : '−'}${money0(Math.abs(v))}`
const cls = (v: number | null | undefined) => (v == null ? '' : v >= 0 ? 'pos' : 'neg')
const nice = (iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

export default function Growth() {
  const [period, setPeriod] = useState(() => localStorage.getItem('ff.growthPeriod') || '12m')
  const [custom, setCustom] = useState({ start: '', end: '' })
  const [d, setD] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<number | null>(null)

  const load = () => {
    const q = new URLSearchParams({ period })
    if (period === 'custom') { if (!custom.start) return; q.set('start', custom.start); if (custom.end) q.set('end', custom.end) }
    api.get<Report>(`/api/wealth/growth?${q}`).then((r) => { setD(r); setError('') }).catch((e) => setError(e.message))
  }
  useEffect(load, [period, custom.start, custom.end]) // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (p: string) => { setPeriod(p); try { localStorage.setItem('ff.growthPeriod', p) } catch { /* ignore */ } }

  const t = d?.total
  const long = t?.annual_pct != null

  return (
    <>
      <div className="seg" role="tablist" aria-label="Time period" style={{ flexWrap: 'wrap' }}>
        {Object.entries(d?.periods ?? { '1m': 'This month', ytd: 'This year', '12m': 'Last 12 months', '3y': '3 years', '5y': '5 years', '10y': '10 years', all: 'Everything' })
          .map(([k, l]) => <button key={k} role="tab" aria-selected={period === k} className={period === k ? 'on' : ''} onClick={() => pick(k)}>{l}</button>)}
        <button role="tab" aria-selected={period === 'custom'} className={period === 'custom' ? 'on' : ''} onClick={() => pick('custom')}>Pick dates</button>
      </div>
      {period === 'custom' && (
        <div className="form" style={{ marginTop: 10 }}>
          <label className="small">From <input type="date" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} /></label>
          <label className="small">To <input type="date" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} /></label>
          {!custom.start && <span className="small muted">Pick a start date.</span>}
        </div>
      )}
      {error && <div className="error">{error}</div>}
      {!d && !error && <div className="muted">Loading…</div>}
      {d && !t && (
        <section className="glass card empty">
          No investment history for this stretch yet. Balances are recorded every time your accounts sync (or you type a value on Accounts).
          To see further back, add past years below.
        </section>
      )}

      {d && t && <>
        <div className="small muted" style={{ margin: '10px 2px' }}>
          {nice(t.since)} to {nice(d.end)}{t.partial && <> · history starts {nice(t.since)}, so that's as far back as this goes</>}
        </div>
        <div className="tiles">
          <div className="glass tile hero"><span className="label">Worth now</span><span className="value">{money0(t.end_value)}</span>
            <span className="sub">{money0(t.start_value)} at the start</span></div>
          <div className="glass tile"><span className="label">You put in</span><span className="value">{money0(t.put_in)}</span>
            <span className="sub">{t.taken_out > 0 ? `${money0(t.taken_out)} taken out` : 'nothing taken out'}</span></div>
          <div className="glass tile"><span className="label">Growth</span><span className={`value ${cls(t.gain)}`}>{signed(t.gain)}</span>
            <span className="sub">{pct(t.return_pct)} return{long ? `, ${pct(t.annual_pct)} a year` : ''}</span></div>
          <div className="glass tile"><span className="label">Share that's growth</span><span className={`value ${cls(t.growth_share_pct)}`}>{pct(t.growth_share_pct)}</span>
            <span className="sub">of the {money0(t.start_value + t.put_in)} invested</span></div>
        </div>

        {d.series.length > 1 && (
          <section className="glass card">
            <h2>Worth vs. money put in</h2>
            <Trend data={d.series} lines={[
              { key: 'value', name: 'Worth', color: 'var(--chart-line)', area: true },
              { key: 'invested', name: 'Money put in', color: 'var(--chart-out)', dash: true },
            ]} />
            <div className="small muted">The gap between the lines is growth. "Money put in" starts at what the accounts were worth on the first day.</div>
          </section>
        )}

        <div className="growth-two">
          <Breakdown title="By kind of investment" rows={d.by_asset} long={long}
            note={d.by_asset.some((r) => r.key === 'unset') ? 'Tell each account what it holds (below) to fill in "Not set yet". A mixed account is split by the percentages you give.' : 'A mixed account is split by the percentages you give it below.'} />
          <Breakdown title="By kind of account" rows={d.by_kind} long={long} note="Retirement, HSA and college accounts come from each account's tax type (Roth / 401(k) / HSA tab)." />
        </div>

        <section className="glass card">
          <h2>Accounts</h2>
          <div className="table-scroll">
            <table className="table statement-table">
              <thead><tr><th>Account</th><th>Holds</th><th className="num">Put in</th><th className="num">Growth</th><th className="num">Return</th><th className="num">Worth</th></tr></thead>
              <tbody>{d.accounts.map((a) => (<Fragment key={a.id}>
                <tr>
                  <td>{a.name}<div className="small muted">{a.kind}{a.partial ? ` · since ${nice(a.since)}` : ''}</div></td>
                  <td className="small">{a.holds} <button className="btn plain small" onClick={() => setEditing(editing === a.id ? null : a.id)}>{editing === a.id ? 'Close' : 'Change'}</button></td>
                  <td className="num">{money0(a.put_in - a.taken_out)}</td>
                  <td className={`num ${cls(a.gain)}`}>{signed(a.gain)}</td>
                  <td className={`num ${cls(a.return_pct)}`}>{pct(a.return_pct)}{a.annual_pct != null && <div className="small muted">{pct(a.annual_pct)}/yr</div>}</td>
                  <td className="num">{money0(a.end_value)}</td>
                </tr>
                {editing === a.id && <tr><td colSpan={6}><Holdings a={a} classes={d.asset_classes} onSaved={() => { setEditing(null); load() }} /></td></tr>}
              </Fragment>))}</tbody>
            </table>
          </div>
        </section>

        {d.holdings.length > 0 && (
          <section className="glass card">
            <div className="toolbar"><h2>Top holdings</h2><span className="chip">from your brokerage · {nice(d.holdings[0].as_of)}</span></div>
            <div className="table-scroll">
              <table className="table band">
                <thead><tr><th>Holding</th><th>Kind</th><th>Account</th><th className="num">Worth</th><th className="num">Gain</th><th className="num">Share</th></tr></thead>
                <tbody>{d.holdings.map((h, i) => (
                  <tr key={i}>
                    <td>{h.symbol && <b>{h.symbol} </b>}<span className={h.symbol ? 'small muted' : ''}>{h.name}</span></td>
                    <td><span className="chip">{SHORT[h.asset_class] ?? 'Unknown'}</span></td>
                    <td><span className="chip">{h.account}</span></td>
                    <td className="num">{money0(h.value)}</td>
                    <td className={`num ${cls(h.gain)}`}>{h.gain == null ? '–' : `${h.gain >= 0 ? '▲' : '▼'} ${money0(Math.abs(h.gain))}`}</td>
                    <td className="num">{h.share_pct == null ? '–' : `${h.share_pct}%`}</td>
                  </tr>))}</tbody>
              </table>
            </div>
            <div className="small muted">What each brokerage reports on its last sync. A holding it doesn't describe shows as Unknown.</div>
          </section>
        )}

        {d.years.length > 1 && (
          <section className="glass card">
            <h2>Year by year</h2>
            <div className="table-scroll">
              <table className="table statement-table">
                <thead><tr><th>Year</th><th className="num">Put in</th><th className="num">Growth</th><th className="num">Return</th><th className="num">Worth at year end</th></tr></thead>
                <tbody>{[...d.years].reverse().map((y) => (
                  <tr key={y.year}><td>{y.year}{y.to_date && <span className="small muted"> so far</span>}{y.partial && <span className="small muted"> (from {nice(y.since)})</span>}</td>
                    <td className="num">{money0(y.put_in - y.taken_out)}</td>
                    <td className={`num ${cls(y.gain)}`}>{signed(y.gain)}</td>
                    <td className={`num ${cls(y.return_pct)}`}>{pct(y.return_pct)}</td>
                    <td className="num">{money0(y.end_value)}</td></tr>))}</tbody>
              </table>
            </div>
          </section>
        )}
      </>}

      {d && <History accounts={d.accounts} onDone={load} />}

      <section className="glass card small muted">
        <b>How it's worked out.</b> Growth is what the accounts are worth now, minus what they were worth at the start, minus the money
        you put in (plus anything you took out). Dividends, interest and fees count as growth. The return % counts each deposit only
        for the part of the time it was invested, so money added last week doesn't drag the percentage down. Over more than a year
        it's also shown per year. "Share that's growth" is growth divided by everything invested. These are estimates to plan with,
        not investment advice.
      </section>
    </>
  )
}

function Breakdown({ title, rows, long, note }: { title: string; rows: Row[]; long: boolean; note: string }) {
  const total = rows.reduce((n, r) => n + Math.max(r.end_value, 0), 0) || 1
  return (
    <section className="glass card">
      <h2>{title}</h2>
      <table className="table">
        <thead><tr><th></th><th className="num">Growth</th><th className="num">Return</th><th className="num">Worth</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.key}><td>{r.name}<div className="bar-mini"><span style={{ width: `${(Math.max(r.end_value, 0) / total) * 100}%` }} /></div></td>
            <td className={`num ${cls(r.gain)}`}>{signed(r.gain)}</td>
            <td className={`num ${cls(r.return_pct)}`}>{pct(r.return_pct)}{long && r.annual_pct != null && <div className="small muted">{pct(r.annual_pct)}/yr</div>}</td>
            <td className="num">{money0(r.end_value)}</td></tr>))}</tbody>
      </table>
      <div className="small muted">{note}</div>
    </section>
  )
}

function Holdings({ a, classes, onSaved }: { a: Acct; classes: Record<string, string>; onSaved: () => void }) {
  const [kind, setKind] = useState(a.asset_class ?? '')
  const [mix, setMix] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.keys(classes).map((k) => [k, a.asset_mix?.[k] != null ? String(a.asset_mix[k]) : ''])))
  const [error, setError] = useState('')
  const sum = Object.values(mix).reduce((n, v) => n + (Number(v) || 0), 0)
  const save = async (e: FormEvent) => {
    e.preventDefault(); setError('')
    try {
      await api.put(`/api/wealth/growth/accounts/${a.id}`, kind === 'mix'
        ? { asset_class: 'mix', asset_mix: Object.fromEntries(Object.entries(mix).filter(([, v]) => Number(v) > 0).map(([k, v]) => [k, Number(v)])) }
        : { asset_class: kind || null })
      onSaved()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="holdings-form" onSubmit={save}>
      <label className="small stack">What does {a.name} hold?
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">Not set</option>
          {Object.entries(classes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          <option value="mix">A mix (give percentages)</option>
        </select></label>
      {kind === 'mix' && (
        <div className="mix-grid">
          {Object.entries(classes).map(([k, l]) => (
            <label key={k} className="small stack" title={l}>{SHORT[k] ?? l} %
              <input type="number" min="0" max="100" step="1" placeholder="0" value={mix[k]} onChange={(e) => setMix({ ...mix, [k]: e.target.value })} /></label>))}
        </div>
      )}
      <div className="form">
        <button className="btn">Save</button>
        {kind === 'mix' && <span className={`small ${Math.round(sum) === 100 ? 'muted' : 'neg'}`}>Adds up to {Math.round(sum)}%{Math.round(sum) !== 100 && ' (it will be scaled to 100%)'}</span>}
        {error && <span className="error small">{error}</span>}
      </div>
    </form>
  )
}

function History({ accounts, onDone }: { accounts: Acct[]; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ account: accounts[0]?.id ?? 0, date: '', balance: '', contributed: '' })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const add = async (e: FormEvent) => {
    e.preventDefault(); setError(''); setMsg('')
    try {
      await api.post(`/api/wealth/growth/accounts/${f.account}/history`, { date: f.date, balance: f.balance, contributed: f.contributed })
      setMsg('Added.'); setF({ ...f, balance: '', contributed: '' }); onDone()
    } catch (err) { setError((err as Error).message) }
  }
  const upload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]; e.target.value = ''
    if (!file) return
    setError(''); setMsg('')
    const body = new FormData(); body.append('file', file)
    try {
      const r = await api.post<{ balances: number; contributions: number; unknown_accounts: string[] }>('/api/wealth/growth/history', body)
      setMsg(`Added ${r.balances} value${r.balances === 1 ? '' : 's'} and ${r.contributions} contribution${r.contributions === 1 ? '' : 's'}.` +
        (r.unknown_accounts.length ? ` Skipped rows for accounts it didn't recognise: ${r.unknown_accounts.join(', ')} (names must match your accounts).` : ''))
      onDone()
    } catch (err) { setError((err as Error).message) }
  }
  if (!accounts.length && !open) return null
  return (
    <section className="glass card">
      <div className="toolbar"><h2>Add past years</h2>
        <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Close' : 'Open'}</button></div>
      <div className="small muted">The app only knows the history since your accounts were connected. To see 5 or 10 years, add what each account
        was worth at the end of past years (from old statements) and how much you put in that year.</div>
      {open && <>
        <form className="form" onSubmit={add} style={{ marginTop: 10 }}>
          <label className="small">Account<select value={f.account} onChange={(e) => setF({ ...f, account: Number(e.target.value) })}>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
          <label className="small">Date<input type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
          <label className="small">Worth on that date<input type="number" step="0.01" placeholder="12100" value={f.balance} onChange={(e) => setF({ ...f, balance: e.target.value })} /></label>
          <label className="small">Put in since the last entry<input type="number" step="0.01" placeholder="5500" value={f.contributed} onChange={(e) => setF({ ...f, contributed: e.target.value })} /></label>
          <button className="btn">Add</button>
        </form>
        <div className="form" style={{ marginTop: 8 }}>
          <label className="btn plain" style={{ display: 'inline-flex', alignItems: 'center' }}>Import a CSV
            <input type="file" accept=".csv,text/csv" onChange={upload} hidden /></label>
          <a className="btn plain" href="/api/wealth/growth/history-template.csv" download>Download the CSV template</a>
          <span className="small muted">Columns: <code>account</code> (its name here), <code>date</code>, <code>balance</code> and/or <code>contributed</code>.
            Use a negative amount for money taken out.</span>
        </div>
      </>}
      {open && <ErasePast onDone={onDone} />}
      {msg && <div className="small pos" style={{ marginTop: 8 }}>{msg}</div>}
      {error && <div className="error small">{error}</div>}
    </section>
  )
}

interface PastRow { account_id: number; account: string; contributions: number; values: number; before: string | null }

function ErasePast({ onDone }: { onDone: () => void }) {
  const [rows, setRows] = useState<PastRow[] | null>(null)
  const [show, setShow] = useState(false)
  const [pick, setPick] = useState<number | null>(null)
  const [before, setBefore] = useState('')
  const [preview, setPreview] = useState<{ contributions: number; values: number } | null>(null)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const load = () => api.get<{ accounts: PastRow[] }>('/api/wealth/growth/history/summary').then((r) => setRows(r.accounts)).catch((e) => setError(e.message))
  useEffect(() => { if (show) load() }, [show])
  const choose = (r: PastRow) => { setPick(r.account_id); setBefore(r.before ?? ''); setPreview(null); setMsg('') }
  const run = async (confirm: boolean) => {
    if (pick == null) return
    setError('')
    try {
      const r = await api.post<{ contributions: number; values: number }>(`/api/wealth/growth/accounts/${pick}/erase`, { before: before || null, confirm })
      if (confirm) { setMsg(`Erased ${r.values} value${r.values === 1 ? '' : 's'} and ${r.contributions} contribution${r.contributions === 1 ? '' : 's'}. Import your history again whenever you're ready.`); setPreview(null); setPick(null); load(); onDone() }
      else setPreview(r)
    } catch (e) { setError((e as Error).message) }
  }
  return (
    <div className="erase-box">
      <button className="btn plain small" onClick={() => setShow(!show)}>{show ? 'Hide' : 'Start over: erase past years…'}</button>
      {show && <div className="erase-body">
        <div className="small muted">Removes the values and contributions you typed in or imported, so you can import a corrected file. Values from
          before the account started syncing are erased; the synced history after that stays. This can't be undone.</div>
        {rows && rows.length === 0 && <div className="small">There's no past history to erase.</div>}
        {rows && rows.length > 0 && <table className="table small">
          <thead><tr><th>Account</th><th className="num">Values</th><th className="num">Contributions</th><th></th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.account_id}><td>{r.account}{r.before && <div className="muted">before {r.before}</div>}</td>
            <td className="num">{r.values}</td><td className="num">{r.contributions}</td>
            <td><button className="btn plain small" onClick={() => choose(r)}>Erase…</button></td></tr>)}</tbody>
        </table>}
        {pick != null && <div className="form">
          <label className="small">Erase values before<input type="date" value={before} onChange={(e) => { setBefore(e.target.value); setPreview(null) }} /></label>
          <span className="small muted">{before ? '' : 'No date: every value recorded for this account is erased.'}</span>
          {!preview && <button className="btn plain" onClick={() => run(false)}>Count what would go</button>}
        </div>}
        {preview && <div className="erase-confirm">
          <span>This erases <b>{preview.values}</b> value{preview.values === 1 ? '' : 's'} and <b>{preview.contributions}</b> contribution{preview.contributions === 1 ? '' : 's'}.</span>
          <span className="form" style={{ gap: 8 }}><button className="btn danger" onClick={() => run(true)}>Yes, erase</button>
            <button className="btn plain" onClick={() => setPreview(null)}>Cancel</button></span>
        </div>}
        {msg && <div className="small pos">{msg}</div>}
        {error && <div className="error small">{error}</div>}
      </div>}
    </div>
  )
}
