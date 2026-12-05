import { useEffect, useState } from 'react'
import { api } from '../api'

type Run = { at: string; seconds: number; ok: boolean; summary: string | null; error: string | null }
type Job = { name: string; label: string; next_run: string | null; running: boolean; runs: Run[] }

/** Admin only: what runs on a timer, when it last ran, and whether it worked. */
export default function JobsSection() {
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const load = () => api.get<{ jobs: Job[] }>('/api/system/jobs').then((r) => setJobs(r.jobs)).catch(() => setJobs([]))
  useEffect(() => { load() }, [])
  if (!jobs) return null
  const runNow = async (name: string) => {
    setBusy(name)
    try { await api.post(`/api/system/jobs/${name}/run`) } finally { setBusy(''); load() }
  }
  const when = (s: string) => new Date(s).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
  return (
    <section className="glass card">
      <h2>Background jobs</h2>
      <div className="small muted">What Fiscally Fit does on its own, and how the last runs went. Kept for 30 days.</div>
      <div className="list small">
        {jobs.map((j) => {
          const last = j.runs[0]
          return (
            <div key={j.name} className="item" style={{ flexWrap: 'wrap' }}>
              <span className={'dot ' + (!last ? '' : last.ok ? 'ok' : 'bad')} style={{ width: 8, height: 8, borderRadius: 999, background: !last ? 'var(--text2)' : last.ok ? 'var(--green)' : 'var(--red)' }} aria-hidden />
              <span style={{ flex: 1, minWidth: 180 }}><b>{j.label}</b><br />
                <span className="muted">{last ? `Last run ${when(last.at)} · ${last.seconds}s · ${last.ok ? 'worked' : 'failed'}` : 'Not run yet'}
                  {j.next_run ? ` · next ${when(j.next_run)}` : j.running ? '' : ' · scheduler off (SYNC_ENABLED=false)'}</span></span>
              <button className="btn plain small" onClick={() => setOpen(open === j.name ? null : j.name)}>{open === j.name ? 'Hide' : 'History'}</button>
              <button className="btn plain small" disabled={!!busy} onClick={() => runNow(j.name)}>{busy === j.name ? 'Running…' : 'Run now'}</button>
              {open === j.name && (
                <div style={{ width: '100%', paddingLeft: 18 }}>
                  {j.runs.length === 0 && <div className="muted">No runs yet.</div>}
                  {j.runs.map((r, i) => (
                    <div key={i} className={r.ok ? 'muted' : 'up'}>{when(r.at)} · {r.seconds}s · {r.ok ? (r.summary ?? 'nothing to do') : r.error}</div>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}
