import { NavLink } from 'react-router-dom'

/** The tabs across the top of every page in the Debt section. */
export default function DebtTabs() {
  return (
    <nav className="seg debt-tabs" aria-label="Debt">
      <NavLink to="/debt" end className={({ isActive }) => (isActive ? 'on' : '')}>Total debt</NavLink>
      <NavLink to="/debt/student" className={({ isActive }) => (isActive ? 'on' : '')}>Student loans</NavLink>
      <NavLink to="/debt/auto" className={({ isActive }) => (isActive ? 'on' : '')}>Auto loan</NavLink>
      <NavLink to="/debt/growth" className={({ isActive }) => (isActive ? 'on' : '')}>Principal vs interest</NavLink>
      <NavLink to="/debt/plan" className={({ isActive }) => (isActive ? 'on' : '')}>Payoff planner</NavLink>
    </nav>
  )
}
