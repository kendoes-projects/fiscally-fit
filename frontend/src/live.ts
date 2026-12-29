import { useEffect } from 'react'

/** Load now, then keep the page current: again when you come back to it, and every minute while it's showing.
 *  The every-minute loads are marked as background, so they don't count as you being there (idle sign-out, PIN lock). */
export function useLive(load: (background: boolean) => void) {
  useEffect(() => {
    load(false)
    let last = Date.now()
    const again = (background: boolean) => {
      if (document.hidden || Date.now() - last < 2000) return  // focus and visibilitychange often come together
      last = Date.now()
      load(background)
    }
    const back = () => again(false)
    const timer = window.setInterval(() => again(true), 60000)
    window.addEventListener('focus', back)
    document.addEventListener('visibilitychange', back)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', back)
      document.removeEventListener('visibilitychange', back)
    }
  }, [load])
}
