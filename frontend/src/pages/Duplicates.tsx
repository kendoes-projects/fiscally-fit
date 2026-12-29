import { useCallback, useEffect, useState } from 'react'
import { api, DupPair, DupTx, Tx } from '../api'
import { useApp } from '../App'
import { money, shortDate } from '../format'

export default function Duplicates() {
  const { book, reloadDupes } = useApp()
  const [pairs, setPairs] = useState<DupPair[] | null>(null)
  const [hidden, setHidden] = useState<Tx[]>([])
  const [tab, setTab] = useState<'review' | 'hidden'>('review')
  const [error, setError] = useState('')
  const [clean, setClean] = useState<{ count: number; can_undo: number; examples: { date: string; amount: number; csv: string; bank: string; account: string }[] } | null>(null)
  const [note, setNote] = useState('')

  const load = useCallback(() => {
    api.get<DupPair[]>('/api/duplicates', { book }).then(setPairs).catch((e) => setError(e.message))
    api.get<Tx[]>('/api/duplicates/hidden', { book }).then(setHidden).catch(() => {})
    api.get<typeof clean>('/api/duplicates/csv-cleanup', { book }).then(setClean).catch(() => setClean(null))
    reloadDupes()
  }, [book, reloadDupes])
  useEffect(load, [load])

  const likely = pairs?.filter((p) => p.confidence === 'likely').length ?? 0
  const hide = async (hideId: number, keepId: number) => {
    await api.post('/api/duplicates/hide', { hide_id: hideId, keep_id: keepId })
    load()
  }
  const keepBoth = async (p: DupPair) => {
    await api.post('/api/duplicates/keep-both', { a: p.a.id, b: p.b.id })
    load()
  }
  const runCleanup = async () => {
    const r = await api.post<{ hidden: number }>(`/api/duplicates/csv-cleanup?book=${book}`)
    setNote(r.hidden === 0 ? 'No CSV rows matched what your bank sent, so nothing was hidden.' : `Hid ${r.hidden} CSV row${r.hidden === 1 ? '' : 's'} that your bank also has. Their categories and notes moved to the bank's version.`)
    load()
  }
  const undoCleanup = async () => {
    const r = await api.post<{ restored: number }>('/api/duplicates/csv-cleanup/undo')
    setNote(`Brought back ${r.restored} CSV row${r.restored === 1 ? '' : 's'}.`)
    load()
  }
  const restore = async (id: number) => {
    await api.post(`/api/transactions/${id}/restore`)
    load()
  }

  return (
    <>
      <div className="toolbar">
        <h1>Duplicates</h1>
        <div className="seg">
          <button className={tab === 'review' ? 'on' : ''} onClick={() => setTab('review')}>To review{pairs && pairs.length > 0 ? ` (${likely} likely, ${pairs.length - likely} possible)` : ''}</button>
          <button className={tab === 'hidden' ? 'on' : ''} onClick={() => setTab('hidden')}>Hidden ({hidden.length})</button>
        </div>
      </div>
      <div className="small muted">
        These look like the same money counted twice — for example a month you typed into the spreadsheet that also came from the bank.
        Hiding one leaves it out of every total. Nothing is deleted, and you can bring it back from "Hidden".
      </div>
      {error && <div className="error">{error}</div>}
      {note && <div className="small good">{note}</div>}
      {clean && (clean.count > 0 || clean.can_undo > 0) && (
        <section className="glass card">
          <div className="toolbar"><h2>CSV rows your bank also has</h2></div>
          {clean.count > 0 ? <>
            <div className="small muted">{clean.count} transaction{clean.count === 1 ? '' : 's'} from a CSV import match{clean.count === 1 ? 'es' : ''} one
              synced from your bank: same account, same amount, within 3 days, even when the wording differs. Fiscally Fit keeps the bank's version,
              moves your category, notes and split onto it (unless you'd already set them there), and hides the CSV copy. Two bank charges are never merged.</div>
            <div className="list">
              {clean.examples.map((x, i) => (
                <div className="item" key={i}>
                  <span className="muted small" style={{ width: 60 }}>{shortDate(x.date)}</span>
                  <span style={{ flex: 1 }}>{x.csv} <span className="muted small">→ keeps “{x.bank}” · {x.account}</span></span>
                  <span>{money(x.amount)}</span>
                </div>
              ))}
              {clean.count > clean.examples.length && <div className="small muted">…and {clean.count - clean.examples.length} more.</div>}
            </div>
            <div className="form"><button className="btn" onClick={runCleanup}>Hide {clean.count} CSV cop{clean.count === 1 ? 'y' : 'ies'}</button>
              {clean.can_undo > 0 && <button className="btn plain" onClick={undoCleanup}>Undo the last cleanup ({clean.can_undo})</button>}</div>
          </> : (
            <div className="form"><span className="small muted">Last cleanup hid {clean.can_undo} CSV row{clean.can_undo === 1 ? '' : 's'}.</span>
              <button className="btn plain" onClick={undoCleanup}>Undo it</button></div>
          )}
        </section>
      )}

      {tab === 'review' && pairs && pairs.length === 0 && <div className="glass card empty">Nothing looks doubled up. 🎉</div>}
      {tab === 'review' && pairs?.map((p) => (
        <section key={`${p.a.id}-${p.b.id}`} className={'glass card ' + (p.confidence === 'likely' ? 'dup-likely' : '')}>
          <div className="toolbar">
            <span className={'tag ' + (p.confidence === 'likely' ? 'tag-warn' : '')}>{p.confidence === 'likely' ? 'Likely duplicate' : 'Possible duplicate'}</span>
            <span className="small muted" style={{ flex: 1 }}>{p.reason}</span>
          </div>
          <div className="split2">
            {[p.a, p.b].map((t) => {
              const other = t.id === p.a.id ? p.b : p.a
              return (
                <DupSide key={t.id} t={t} suggested={p.suggest_hide === t.id} onHide={() => hide(t.id, other.id)} />
              )
            })}
          </div>
          <button className="btn plain" style={{ alignSelf: 'flex-start' }} onClick={() => keepBoth(p)}>They're both real — keep both</button>
        </section>
      ))}

      {tab === 'hidden' && (
        <section className="glass card">
          {hidden.length === 0 && <div className="muted small">Nothing hidden.</div>}
          <div className="list">
            {hidden.map((t) => (
              <div className="item" key={t.id}>
                <span className="muted small" style={{ width: 60 }}>{shortDate(t.posted)}</span>
                <span style={{ flex: 1 }}>{t.payee} <span className="muted small">· {t.account}</span></span>
                <span>{money(t.amount)}</span>
                <button className="btn plain" onClick={() => restore(t.id)}>Restore</button>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  )
}

function DupSide({ t, suggested, onHide }: { t: DupTx; suggested: boolean; onHide: () => void }) {
  return (
    <div className="sub-card">
      <div className="line"><b>{t.payee}</b><b>{money(t.amount)}</b></div>
      <div className="muted small">{shortDate(t.posted)} · {t.account} · {t.category ?? 'no category'}</div>
      <div className="muted small">{t.source}</div>
      <button className={'btn ' + (suggested ? '' : 'plain')} style={{ marginTop: 6 }} onClick={onHide}>
        Hide this one{suggested ? ' (suggested)' : ''}
      </button>
    </div>
  )
}
