import { ReactNode, useEffect, useRef, useState } from 'react'

/** On a computer the buttons show inline as usual. On a phone they fold into one dropdown button. */
export default function PhoneMenu({ label = 'Actions', children }: { label?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', esc) }
  }, [open])
  return (
    <div className={'pmenu' + (open ? ' open' : '')} ref={ref}>
      <button type="button" className="btn plain pmenu-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        {label}<span className="pmenu-chev" aria-hidden>▾</span></button>
      <div className="pmenu-list" role="menu" onClick={(e) => { if ((e.target as HTMLElement).closest('button, a')) setOpen(false) }}>
        {children}
      </div>
    </div>
  )
}
