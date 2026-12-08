import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Account, api } from '../api'
import { money } from '../format'

/** Your accounts as a deck of gradient cards. On a phone it's a swipeable stack; on a computer the cards sit side by side.
 *  Card numbers are never stored — the "•••• 1234" ending comes from the account's name when the bank includes it. */
const SKINS = ['rose', 'blush', 'lilac', 'plum', 'dawn']
const KIND: Record<string, string> = { checking: 'Checking', savings: 'Savings', credit: 'Credit card', loan: 'Loan', investment: 'Investments' }
const ORDER: Record<string, number> = { checking: 0, credit: 1, savings: 2, investment: 3, loan: 4 }

const ending = (a: Account) => (`${a.display_name ?? ''} ${a.name}`.match(/(?:••|\*{2,}|x|X|#|-|\s)(\d{4})\s*\)?\s*$/) || [])[1]
const title = (a: Account) => (a.display_name || a.name).replace(/\s*(?:••|\*{2,}|x|X|#|-)\s?\d{4}\s*\)?\s*$/, '').trim()

export default function CardDeck() {
  const [accts, setAccts] = useState<Account[] | null>(null)
  const [active, setActive] = useState(0)
  const rail = useRef<HTMLDivElement>(null)
  useEffect(() => {
    api.get<Account[]>('/api/accounts').then((all) => setAccts(all
      .filter((a) => !a.hidden && a.book === 'personal')
      .sort((a, b) => (ORDER[a.type] ?? 9) - (ORDER[b.type] ?? 9) || Math.abs(b.balance) - Math.abs(a.balance))
      .slice(0, 8))).catch(() => setAccts([]))
  }, [])
  const onScroll = () => {
    const el = rail.current
    if (!el) return
    const w = (el.firstElementChild as HTMLElement | null)?.offsetWidth ?? 1
    setActive(Math.round(el.scrollLeft / (w + 14)))
  }
  const go = (i: number) => {
    const el = rail.current
    const card = el?.children[i] as HTMLElement | undefined
    if (el && card) el.scrollTo({ left: card.offsetLeft - el.offsetLeft, behavior: 'smooth' })
  }
  if (!accts || accts.length === 0) return null
  return (
    <section className="deck" aria-label="Your accounts">
      <div className="deck-heading"><h2>Your accounts</h2><Link to="/accounts">View all →</Link></div>
      <div className="deck-rail" ref={rail} onScroll={onScroll}>
        {accts.map((a, i) => {
          const end = ending(a)
          const owe = a.type === 'credit' || a.type === 'loan'
          return (
            <Link key={a.id} to={`/transactions?account=${a.id}`} className={`bank-card skin-${SKINS[i % SKINS.length]}${i === active ? ' active' : ''}`}
              style={{ animationDelay: `${Math.min(i, 4) * 70}ms` }} title={`See ${a.label} transactions`}>
              <span className="sheen" aria-hidden />
              <div className="bc-top">
                <span className="bc-name">{title(a)}</span>
                {!title(a).toLowerCase().includes((KIND[a.type] ?? a.type).toLowerCase().split(' ')[0]) && <span className="bc-kind">{KIND[a.type] ?? a.type}</span>}
              </div>
              <div className="bc-num" aria-label={end ? `ending in ${end}` : undefined}>
                {end ? <>•••• •••• •••• <b>{end}</b></> : <span className="bc-dots">•••• •••• ••••</span>}
              </div>
              <div className="bc-bottom">
                <div><div className="bc-label">{owe ? 'Owed' : 'Balance'}</div>
                  <div className="bc-bal">{money(owe ? Math.abs(a.balance) : a.balance)}</div></div>
                {a.institution && <span className="bc-pill">{a.institution.replace(/\b(Bank|N\.?A\.?|Financial|Credit Union)\b/gi, '').trim() || a.institution}</span>}
              </div>
            </Link>
          )
        })}
      </div>
      {accts.length > 1 && (
        <div className="deck-dots" role="tablist" aria-label="Accounts">
          {accts.map((a, i) => <button key={a.id} role="tab" aria-selected={i === active} aria-label={a.label}
            className={i === active ? 'on' : ''} onClick={() => go(i)} />)}
        </div>
      )}
    </section>
  )
}
