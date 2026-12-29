import { useEffect } from 'react'

/** Load now, then keep the page current: again when you come back to it, and every minute while it's showing.
 *  The every-minute loads are marked as background, so they don't count as you being there (idle sign-out, PIN lock).
 *  `current` says whether an answer is still wanted: false once a newer load started or the page moved on. */
export function useLive(load: (background: boolean, current: () => boolean) => void) {
  useEffect(() => {
    let last = Date.now(), newest = 0
    const run = (background: boolean) => { const mine = ++newest; load(background, () => mine === newest) }
    run(false)
    const again = (background: boolean) => {
      if (document.hidden || Date.now() - last < 2000) return  // focus and visibilitychange often come together
      if (!background) last = Date.now()
      run(background)
    }
    const back = () => again(false)
    const timer = window.setInterval(() => again(true), 60000)
    window.addEventListener('focus', back)
    document.addEventListener('visibilitychange', back)
    return () => {
      newest = -1
      window.clearInterval(timer)
      window.removeEventListener('focus', back)
      document.removeEventListener('visibilitychange', back)
    }
  }, [load])
}
