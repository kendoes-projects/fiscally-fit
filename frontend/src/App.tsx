import { Suspense, createContext, lazy, useCallback, useContext, useEffect, useState } from 'react'
import Tour from './components/Tour'
import LogoMark from './components/LogoMark'
import type React from 'react'
import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Icon } from './components/Icons'
import { useLive } from './live'
import { when } from './format'
import { AISettings, api, AuthStatus, Book, Category, Me, People, SyncStatus } from './api'
import Login from './pages/Login'
import LockScreen from './components/LockScreen'
import Dashboard from './pages/Dashboard'
const Transactions = lazy(() => import('./pages/Transactions'))
const Accounts = lazy(() => import('./pages/Accounts'))
const House = lazy(() => import('./pages/House'))
const Sheet = lazy(() => import('./pages/Sheet'))
const Rules = lazy(() => import('./pages/Rules'))
const Settings = lazy(() => import('./pages/Settings'))
const Duplicates = lazy(() => import('./pages/Duplicates'))
const ForecastPage = lazy(() => import('./pages/ForecastPage'))
const Ask = lazy(() => import('./pages/Ask'))
const Upkeep = lazy(() => import('./pages/Upkeep'))
const Supplies = lazy(() => import('./pages/Supplies'))
const Bills = lazy(() => import('./pages/Bills'))
const Receipts = lazy(() => import('./pages/Receipts'))
const Inbox = lazy(() => import('./pages/Inbox'))
const HomeInfo = lazy(() => import('./pages/HomeInfo'))
const Goals = lazy(() => import('./pages/Goals'))
const Debt = lazy(() => import('./pages/Debt'))
const PayoffPlanner = lazy(() => import('./pages/PayoffPlanner'))
const FullReview = lazy(() => import('./pages/FullReview'))
const CalendarPage = lazy(() => import('./pages/CalendarPage'))
const SetAsides = lazy(() => import('./pages/SetAsides'))
const CarPage = lazy(() => import('./pages/CarPage'))
const Statement = lazy(() => import('./pages/Statement'))
const DebtGrowth = lazy(() => import('./pages/DebtGrowth'))
const Wealth = lazy(() => import('./pages/Wealth'))
const Scenarios = lazy(() => import('./pages/Scenarios'))
const Assets = lazy(() => import('./pages/Assets'))
const Timeline = lazy(() => import('./pages/Timeline'))
const Loans = lazy(() => import('./pages/Loans'))
const SharePage = lazy(() => import('./pages/SharePage'))
const Join = lazy(() => import('./pages/Join'))
const PeoplePage = lazy(() => import('./pages/People'))
const Budgets = lazy(() => import('./pages/Budgets'))
const Review = lazy(() => import('./pages/Review'))
const CashFlow = lazy(() => import('./pages/CashFlow'))

interface Ctx {
  me: Me
  reloadAuth: () => void
  book: Book
  setBook: (b: Book) => void
  people: People
  categories: Category[]
  reloadCategories: () => void
  sync: SyncStatus | null
  reloadSync: (background?: boolean) => void
  ai: AISettings | null
  reloadAI: () => void
  dupes: Record<Book, number>
  reviewCount: Record<Book, number>
  reloadReview: (background?: boolean) => void
  reloadDupes: () => void
  homeSummary: { overdue: number; due_soon: number; shopping: number }
  reloadHome: () => void
  unread: number
  reloadInbox: () => void
  receiptsWaiting: number
  reloadReceipts: () => void
}
const AppCtx = createContext<Ctx>(null as unknown as Ctx)
// Horizon and Citrus are light themes: they ride on every :root.light rule, then add their own colours
export const themeClass = (t: string) => (t === 'horizon' || t === 'citrus' ? `light ${t}` : t)

export const useApp = () => useContext(AppCtx)

export default function App() {
  const loc = useLocation()
  const wait = <div className="center muted">Loading…</div>
  if (loc.pathname.startsWith('/share/')) return <Suspense fallback={wait}><SharePage token={loc.pathname.split('/')[2] ?? ''} /></Suspense>
  if (loc.pathname.startsWith('/join/')) return <Suspense fallback={wait}><Join token={loc.pathname.split('/')[2] ?? ''} /></Suspense>
  return <MainApp />
}

function MainApp() {
  const [auth, setAuth] = useState<AuthStatus | null>(null)
  const [book, setBookState] = useState<Book>((localStorage.getItem('ledger.book') as Book) || 'personal')
  const [categories, setCategories] = useState<Category[]>([])
  const [sync, setSync] = useState<SyncStatus | null>(null)
  const [ai, setAI] = useState<AISettings | null>(null)
  const [dupes, setDupes] = useState<Record<Book, number>>({ personal: 0, house: 0 })
  const [reviewCount, setReviewCount] = useState<Record<Book, number>>({ personal: 0, house: 0 })
  const [homeSummary, setHomeSummary] = useState({ overdue: 0, due_soon: 0, shopping: 0 })
  const [unread, setUnread] = useState(0)
  const [receiptsWaiting, setReceiptsWaiting] = useState(0)
  const [menu, setMenu] = useState(false)  // phones: the full menu as a sheet
  const [locked, setLocked] = useState(false)
  useEffect(() => {
    const on = () => setLocked(true)
    window.addEventListener('ledger:locked', on)
    return () => window.removeEventListener('ledger:locked', on)
  }, [])
  useEffect(() => { if (auth?.locked) setLocked(true) }, [auth])
  useEffect(() => {  // PIN lock: lock the screen after the chosen idle time, even without a page load
    const mins = auth?.logged_in ? auth.lock_minutes ?? 0 : 0
    if (!mins || locked) return
    let last = Date.now()
    const touch = () => { last = Date.now() }
    const evs = ['pointerdown', 'keydown', 'scroll', 'touchstart']
    evs.forEach((e) => window.addEventListener(e, touch, { passive: true }))
    const check = () => {
      if (Date.now() - last > mins * 60000) api.post('/api/auth/lock').catch(() => {}).finally(() => setLocked(true))
    }
    const t = window.setInterval(check, 15000)
    document.addEventListener('visibilitychange', check)
    return () => { evs.forEach((e) => window.removeEventListener(e, touch)); window.clearInterval(t); document.removeEventListener('visibilitychange', check) }
  }, [auth, locked])
  const where = useLocation()
  useEffect(() => { setMenu(false); window.scrollTo(0, 0) }, [where.pathname])
  useEffect(() => { document.body.classList.toggle('menu-open', menu) }, [menu])

  const loadAuth = useCallback(() => {
    api.get<AuthStatus>('/api/auth/status').then(setAuth).catch(() => setAuth(null))
  }, [])
  useEffect(() => {
    loadAuth()
    const onUnauth = () => loadAuth()
    window.addEventListener('ledger:unauthorized', onUnauth)
    return () => window.removeEventListener('ledger:unauthorized', onUnauth)
  }, [loadAuth])

  const reloadCategories = useCallback(() => {
    api.get<Category[]>('/api/categories', { book }).then(setCategories).catch(() => {})
  }, [book])
  const reloadSync = useCallback((background = false) => {
    api.get<SyncStatus>('/api/simplefin/status', undefined, background).then(setSync).catch(() => {})
  }, [])

  const reloadAI = useCallback(() => {
    api.get<AISettings>('/api/ai/settings').then(setAI).catch(() => {})
  }, [])
  const reloadReview = useCallback((background = false) => {
    api.get<Record<Book, number>>('/api/review/counts', undefined, background).then(setReviewCount).catch(() => {})
  }, [])
  const reloadDupes = useCallback(() => {
    api.get<Record<Book, number>>('/api/duplicates/count').then(setDupes).catch(() => {})
  }, [])

  const reloadHome = useCallback(() => {
    api.get<{ overdue: number; due_soon: number; shopping: number }>('/api/home/summary').then(setHomeSummary).catch(() => {})
  }, [])

  const reloadInbox = useCallback(() => {
    api.get<{ unread: number }>('/api/inbox').then((r) => setUnread(r.unread)).catch(() => {})
  }, [])
  const reloadReceipts = useCallback(() => {
    api.get<{ requests: unknown[] }>('/api/receipts').then((r) => setReceiptsWaiting(r.requests.length)).catch(() => {})
  }, [])

  useEffect(() => {
    if (auth?.logged_in) {
      reloadInbox()
      reloadReceipts()
      reloadHome()
      reloadCategories()
      reloadAI()
      reloadDupes()
    }
  }, [auth?.logged_in, reloadCategories, reloadAI, reloadDupes, reloadHome, reloadInbox, reloadReceipts])

  useLive(useCallback((background: boolean) => {
    if (auth?.logged_in) { reloadSync(background); reloadReview(background) }
  }, [auth?.logged_in, reloadSync, reloadReview]))

  const setBook = (b: Book) => {
    localStorage.setItem('ledger.book', b)
    setBookState(b)
  }

  if (!auth) return <div className="center muted">Loading…</div>
  if (!auth.logged_in || !auth.user) return <Login setupNeeded={auth.setup_needed} demo={!!auth.demo} onDone={loadAuth} />
  if (locked) return <LockScreen name={auth.user.display_name || auth.user.username} onUnlocked={() => window.location.reload()} />
  const me = auth.user
  const attention = (sync?.needs_login?.length ?? 0) + (sync?.last_status?.errors?.length ?? 0)
  if (!me.house_access && book === 'house') setTimeout(() => setBook('personal'), 0)

  const logout = async () => {
    await api.post('/api/auth/logout')
    loadAuth()
  }

  return (
    <AppCtx.Provider value={{ me, reloadAuth: loadAuth, book, setBook, people: auth.people, categories, reloadCategories, sync, reloadSync, ai, reloadAI, dupes, reloadDupes, reviewCount, reloadReview, homeSummary, reloadHome, unread, reloadInbox, receiptsWaiting, reloadReceipts }}>
      <div className={'ambient ' + book}><span className="o1" /><span className="o2" /></div>
      <header className="phone-top glass">
        <NavLink to="/" className="brand-sm" aria-label="Home"><span className="logo"><LogoMark /></span></NavLink>
        {me.house_access ? <div className="seg mini" role="tablist" aria-label="Book">
          <button role="tab" aria-selected={book === 'personal'} className={book === 'personal' ? 'on' : ''} onClick={() => setBook('personal')}>Personal</button>
          <button role="tab" aria-selected={book === 'house'} className={book === 'house' ? 'on' : ''} onClick={() => setBook('house')}>House</button>
        </div> : <b className="phone-title">Fiscally Fit</b>}
        <NavLink to="/inbox" className="bell" aria-label={`Notifications${unread ? `, ${unread} new` : ''}`}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.7 21a2 2 0 0 1-3.4 0" /></svg>
          {unread > 0 && <span className="badge">{unread}</span>}
        </NavLink>
      </header>
      <nav className="tabbar glass" aria-label="Quick">
        <NavLink to="/" end><Icon name="dashboard" /><span>Home</span></NavLink>
        <NavLink to="/transactions"><Icon name="transactions" /><span>Activity</span></NavLink>
        <NavLink to="/budgets"><Icon name="budgets" /><span>Budgets</span></NavLink>
        {book === 'house'
          ? <NavLink to="/house" end><Icon name="house" /><span>House</span>{homeSummary.overdue > 0 && <span className="badge">{homeSummary.overdue}</span>}</NavLink>
          : <NavLink to="/review"><Icon name="review" /><span>Review</span>{reviewCount[book] > 0 && <span className="badge">{reviewCount[book]}</span>}</NavLink>}
        <button type="button" className={menu ? 'active' : ''} onClick={() => setMenu(!menu)} aria-expanded={menu}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
          <span>More</span>{!menu && receiptsWaiting + (dupes[book] || 0) > 0 && <span className="badge">{receiptsWaiting + (dupes[book] || 0)}</span>}
        </button>
      </nav>
      <div className="shell">
        {menu && <div className="menu-scrim" onClick={() => setMenu(false)} />}
        <nav className={'glass nav' + (menu ? ' open' : '')} aria-label="Main">
          <div className="menu-head"><b>Menu</b><button type="button" className="btn plain small" onClick={() => setMenu(false)}>Close</button></div>
          <div className="brand"><span className="logo"><LogoMark /></span>Fiscally Fit
            <NavLink to="/inbox" className="bell" aria-label={`Notifications${unread ? `, ${unread} new` : ''}`}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.7 21a2 2 0 0 1-3.4 0" /></svg>
              {unread > 0 && <span className="badge">{unread}</span>}
            </NavLink>
          </div>
          <NavLink to="/" end className="nl"><Icon name="dashboard" />Dashboard</NavLink>
          <NavLink to="/review" className="nl"><Icon name="review" />Review{reviewCount[book] > 0 && <span className="badge">{reviewCount[book]}</span>}</NavLink>
          <NavLink to="/transactions" className="nl"><Icon name="transactions" />Transactions</NavLink>
          {book === 'house' && (
            <NavGroup id="home" icon="house" label="Home" badge={homeSummary.overdue} items={[
              { to: '/house', end: true, icon: 'house', label: <>Settle up &amp; bills</> },
              { to: '/sheet', icon: 'sheet', label: 'Spreadsheet' },
              { to: '/upkeep', icon: 'upkeep', label: 'Upkeep', badge: homeSummary.overdue },
              { to: '/supplies', icon: 'supplies', label: 'Supplies', badge: homeSummary.shopping, blue: true },
              { to: '/home-info', icon: 'info', label: 'Home info' },
            ]} />
          )}
          <NavGroup id="spending" icon="cashflow" label="Spending" items={[
            { to: '/cashflow', icon: 'cashflow', label: 'Cash flow' },
            { to: '/bills', icon: 'bills', label: <>Bills &amp; subscriptions</> },
            { to: '/calendar', icon: 'calendar', label: book === 'house' ? 'Cash forecast' : <>Bills &amp; paydays</> },
            { to: '/statement', icon: 'receipt', label: 'Monthly statement' },
          ]} />
          <NavGroup id="budgets" icon="budgets" label="Budgets & goals" items={[
            { to: '/budgets', icon: 'budgets', label: 'Budgets' },
            { to: '/set-asides', icon: 'goals', label: 'Set-asides' },
            ...(book === 'personal' ? [{ to: '/goals', icon: 'goals', label: 'Goals' }] : []),
          ]} />
          <NavGroup id="plan" icon="forecast" label="Planning" items={[
            { to: '/forecast', icon: 'forecast', label: 'Forecast' },
            ...(book === 'personal' ? [
              { to: '/scenarios', icon: 'sparkle', label: 'What if' },
              { to: '/timeline', icon: 'calendar', label: 'Timeline' },
            ] : []),
          ]} />
          {book === 'personal' ? (
            <NavGroup id="wealth" icon="bank" label="Debt & wealth" items={[
              { to: '/debt', icon: 'debt', label: 'Debt' },
              { to: '/wealth', icon: 'chart', label: 'Investments' },
              { to: '/accounts', icon: 'accounts', label: <>Accounts &amp; net worth</> },
              { to: '/assets', icon: 'shield', label: 'Assets' },
              { to: '/car', icon: 'car', label: 'Car' },
            ]} />
          ) : <NavLink to="/accounts" className="nl"><Icon name="accounts" />Accounts</NavLink>}
          <NavGroup id="tools" icon="rules" label="Tools" badge={receiptsWaiting + (dupes[book] || 0)} items={[
            { to: '/full-review', icon: 'ask', label: 'Full review' },
            { to: '/receipts', icon: 'receipts', label: 'Receipts', badge: receiptsWaiting },
            { to: '/duplicates', icon: 'duplicates', label: 'Duplicates', badge: dupes[book] },
            ...(ai?.available ? [{ to: '/ask', icon: 'ask', label: 'Ask' }] : []),
            { to: '/rules', icon: 'rules', label: <>Rules &amp; categories</> },
          ]} />
          <div className="nav-sep" />
          {me.is_admin && <NavLink to="/people" className="nl"><Icon name="people" />People</NavLink>}
          <NavLink to="/settings" className="nl"><Icon name="settings" />Settings</NavLink>
          <div className="status">
            {sync?.updated_at ? <>Synced {when(sync.updated_at)}</>
              : sync?.connected || sync?.plaid ? 'Bank connected, not synced yet'
              : <>No bank connected · <NavLink to="/settings" style={{ padding: 0 }}>connect</NavLink></>}
            {sync?.last_status && !sync.last_status.ok && <div className="error small">Last sync failed</div>}
            {attention > 0 && <div><NavLink to="/settings" className="up" style={{ padding: 0 }}>{attention} bank connection{attention > 1 ? 's need' : ' needs'} attention →</NavLink></div>}
          </div>
          <button className="btn plain" style={{ marginTop: 8 }} onClick={logout}>Sign out</button>
        </nav>
        <main className="main">
          <div className="toolbar book-bar">
            {me.house_access ? <div className="seg" role="tablist" aria-label="Book">
              <button role="tab" aria-selected={book === 'personal'} className={book === 'personal' ? 'on' : ''} onClick={() => setBook('personal')}>Personal</button>
              <button role="tab" aria-selected={book === 'house'} className={book === 'house' ? 'on' : ''} onClick={() => setBook('house')}>House</button>
            </div> : <div className="small muted no-print">Signed in as {me.display_name}</div>}
            {sync && sync.unassigned_accounts > 0 && (
              <NavLink to="/accounts" className="small">{sync.unassigned_accounts} new account{sync.unassigned_accounts > 1 ? 's' : ''} to assign →</NavLink>
            )}
          </div>
          <Suspense fallback={<div className="muted" style={{ padding: 24 }}>Loading…</div>}>
          <Routes>
            <Route path="/" element={<Dashboard key={book} />} />
            <Route path="/transactions" element={<Transactions key={book} />} />
            <Route path="/accounts" element={<Accounts key={book} />} />
            <Route path="/house" element={book === 'house' ? <House /> : <Navigate to="/" />} />
            <Route path="/sheet" element={book === 'house' ? <Sheet /> : <Navigate to="/" />} />
            <Route path="/rules" element={<Rules key={book} />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/forecast" element={<ForecastPage key={book} />} />
            <Route path="/duplicates" element={<Duplicates key={book} />} />
            <Route path="/ask" element={<Ask key={book} />} />
            <Route path="/upkeep" element={book === 'house' ? <Upkeep /> : <Navigate to="/" />} />
            <Route path="/supplies" element={book === 'house' ? <Supplies /> : <Navigate to="/" />} />
            <Route path="/home-info" element={<HomeInfo />} />
            <Route path="/bills" element={<Bills key={book} />} />
            <Route path="/receipts" element={<Receipts />} />
            <Route path="/inbox" element={<Inbox />} />
            <Route path="/goals" element={<Goals />} />
            <Route path="/debt" element={book === 'personal' ? <Debt /> : <Navigate to="/" />} />
            <Route path="/debt/student" element={book === 'personal' ? <Loans /> : <Navigate to="/" />} />
            <Route path="/debt/auto" element={book === 'personal' ? <Loans kind="auto" /> : <Navigate to="/" />} />
            <Route path="/full-review" element={<FullReview />} />
            <Route path="/set-asides" element={<SetAsides />} />
            <Route path="/statement" element={<Statement />} />
            <Route path="/car" element={book === 'personal' ? <CarPage /> : <Navigate to="/" />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/wealth" element={book === 'personal' ? <Wealth /> : <Navigate to="/" />} />
            <Route path="/assets" element={book === 'personal' ? <Assets /> : <Navigate to="/" />} />
            <Route path="/timeline" element={book === 'personal' ? <Timeline /> : <Navigate to="/" />} />
            <Route path="/scenarios" element={book === 'personal' ? <Scenarios /> : <Navigate to="/" />} />
            <Route path="/debt/growth" element={book === 'personal' ? <DebtGrowth /> : <Navigate to="/" />} />
            <Route path="/debt/plan" element={book === 'personal' ? <PayoffPlanner /> : <Navigate to="/" />} />
            <Route path="/loans" element={<Navigate to="/debt/student" replace />} />
            <Route path="/auto-loan" element={<Navigate to="/debt/auto" replace />} />
            <Route path="/budgets" element={<Budgets key={book} />} />
            <Route path="/review" element={<Review key={book} />} />
            <Route path="/cashflow" element={<CashFlow key={book} />} />
            <Route path="/people" element={me.is_admin ? <PeoplePage /> : <Navigate to="/" />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
          </Suspense>
        </main>
      </div>
      <Tour />
    </AppCtx.Provider>
  )
}


interface NavItem { to: string; icon: string; label: React.ReactNode; end?: boolean; badge?: number; blue?: boolean }

/** A collapsible section of the side menu. Opens by itself when you're on one of its pages; remembers what you opened. */
function NavGroup({ id, icon, label, items, badge }: { id: string; icon: string; label: string; items: NavItem[]; badge?: number }) {
  const loc = useLocation()
  const here = items.some((i) => (i.end ? loc.pathname === i.to : loc.pathname === i.to || loc.pathname.startsWith(i.to + '/')))
  const key = `ledger.nav.${id}`
  const [open, setOpen] = useState<boolean>(() => { try { return localStorage.getItem(key) === '1' } catch { return false } })
  const shown = open || here
  const flip = () => { const v = !shown; setOpen(v); try { localStorage.setItem(key, v ? '1' : '0') } catch { /* ignore */ } }
  if (items.length === 1) {
    const i = items[0]
    return <NavLink to={i.to} end={i.end} className="nl"><Icon name={i.icon} />{i.label}{i.badge ? <span className={'badge' + (i.blue ? ' blue' : '')}>{i.badge}</span> : null}</NavLink>
  }
  return (
    <div className={'nav-sec' + (shown ? ' open' : '') + (here ? ' here' : '')}>
      <button type="button" className="nl nav-sec-head" aria-expanded={shown} onClick={flip}>
        <Icon name={icon} />{label}
        {!shown && badge ? <span className="badge">{badge}</span> : null}
        <span className="chev" aria-hidden>{shown ? '▾' : '▸'}</span>
      </button>
      {shown && (
        <div className="nav-sub">
          {items.map((i) => (
            <NavLink key={i.to} to={i.to} end={i.end} className="nl sub"><Icon name={i.icon} />{i.label}
              {i.badge ? <span className={'badge' + (i.blue ? ' blue' : '')}>{i.badge}</span> : null}</NavLink>
          ))}
        </div>
      )}
    </div>
  )
}
