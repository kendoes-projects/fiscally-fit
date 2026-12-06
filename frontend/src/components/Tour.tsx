import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useApp } from '../App'
import LogoMark from './LogoMark'

/** A short welcome tour: shown once after your first sign-in, and again from Settings → About
 *  or the Getting started card (both fire the "ff:tour" event). */
const KEY = 'ff.tour'

type Step = { title: string; body: string; go?: [string, string] }

export function startTour() { window.dispatchEvent(new Event('ff:tour')) }

export default function Tour() {
  const { me } = useApp()
  const nav = useNavigate()
  const [i, setI] = useState<number | null>(() => (localStorage.getItem(KEY) ? null : 0))
  useEffect(() => {
    const open = () => setI(0)
    window.addEventListener('ff:tour', open)
    return () => window.removeEventListener('ff:tour', open)
  }, [])
  useEffect(() => {
    if (i == null) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  if (i == null) return null

  const steps: Step[] = [
    { title: `Welcome${me.display_name ? `, ${me.display_name.split(' ')[0]}` : ''}`,
      body: 'Fiscally Fit has two sides. Personal is your own money, which only you can see. House is the money you share with the person you live with: who paid what, and who owes whom. Switch between them at the top of the menu.' },
    { title: 'Bring your money in',
      body: 'Connect your bank in Settings (SimpleFIN or Plaid) and it syncs every morning. No bank connection? Import a CSV export from your bank or another budgeting app on the Transactions page.',
      go: ['/settings', 'Open Settings'] },
    { title: 'Check new transactions in Review',
      body: 'New transactions land in Review with a suggested category. Fix any that are wrong and tick ✓. Once a week a wrap-up card sums up the week; "Finish week" is optional and can be undone right after.',
      go: ['/review', 'Open Review'] },
    { title: 'Set your budgets',
      body: 'Give each category a monthly limit and watch it fill up. Already have a plan in a spreadsheet? Import it as a CSV from the Budgets page, or type it in by hand.',
      go: ['/budgets', 'Open Budgets'] },
    { title: 'Plan ahead',
      body: 'Safe to spend tells you what you can spend until payday. Cash flow, Debt, Investments and What if live under Spending, Debt & wealth and Tools in the menu.',
      go: ['/calendar', 'See Safe to spend'] },
    { title: 'Make it yours',
      body: 'Settings has notifications, local AI, sign-in safety and themes. Use the search box at the top of Settings to find anything. You can replay this tour from Settings → About.',
      go: ['/settings', 'Open Settings'] },
  ]
  const step = steps[i]
  const last = i === steps.length - 1
  function close() { localStorage.setItem(KEY, 'done'); setI(null) }

  return (
    <div className="tour-scrim" role="dialog" aria-modal="true" aria-labelledby="tour-title" onClick={(e) => e.target === e.currentTarget && close()}>
      <div className="glass card tour">
        <div className="tour-head">
          <span className="logo"><LogoMark /></span>
          <span className="small muted">{i + 1} of {steps.length}</span>
          <button className="btn plain small" onClick={close} aria-label="Close the tour">Skip</button>
        </div>
        <h2 id="tour-title">{step.title}</h2>
        <p>{step.body}</p>
        <div className="tour-dots" aria-hidden="true">{steps.map((_, n) => <span key={n} className={n === i ? 'on' : ''} />)}</div>
        <div className="form tour-actions">
          {i > 0 && <button className="btn plain" onClick={() => setI(i - 1)}>Back</button>}
          {step.go && <button className="btn plain" onClick={() => { nav(step.go![0]); close() }}>{step.go[1]}</button>}
          <button className="btn" onClick={() => (last ? close() : setI(i + 1))} autoFocus>{last ? 'Done' : 'Next'}</button>
        </div>
      </div>
    </div>
  )
}
