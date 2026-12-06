import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Account, api } from '../api'
import { useApp } from '../App'
import { startTour } from './Tour'

/** First-run checklist: shown until you have an account (or hide it). */
export default function GettingStarted() {
  const { me, sync } = useApp()
  const [accts, setAccts] = useState<Account[] | null>(null)
  const [hidden, setHidden] = useState(() => localStorage.getItem('ff.gettingStarted') === 'hidden')
  useEffect(() => { api.get<Account[]>('/api/accounts').then(setAccts).catch(() => setAccts([])) }, [])
  if (hidden || !accts || accts.length > 0) return null
  const hide = () => { localStorage.setItem('ff.gettingStarted', 'hidden'); setHidden(true) }
  const steps: [string, string, string, boolean][] = [
    ['Connect your bank', 'SimpleFIN or Plaid bring in balances and transactions every day.', '/settings', !!(sync?.connected || sync?.plaid)],
    ['Or import a CSV', 'Bank exports and budgeting-app exports (Mint, Monarch, Copilot…) work.', '/transactions', false],
    ['Invite the person you share bills with', 'They get their own private side and the shared House side.', '/people', false],
    ['Optional: local AI', 'Point it at Ollama to sort charges and answer questions; nothing leaves your server.', '/settings', false],
    ['Optional: phone notifications', 'Daily digest, big charges, low balance, new sign-ins (via ntfy).', '/settings', false],
  ]
  return (
    <section className="glass card getting-started">
      <div className="toolbar"><h2>Getting started</h2><span className="form" style={{ gap: 6 }}>
        <button className="btn plain small" onClick={startTour}>Take the tour</button>
        <button className="btn plain small" onClick={hide}>Hide</button></span></div>
      <ol>
        {steps.filter((s) => me.is_admin || !s[0].startsWith('Invite')).map(([t, d, to, done]) => (
          <li key={t} className={done ? 'done' : ''}><Link to={to}><b>{t}</b></Link><span className="small muted">{d}</span></li>
        ))}
      </ol>
    </section>
  )
}
