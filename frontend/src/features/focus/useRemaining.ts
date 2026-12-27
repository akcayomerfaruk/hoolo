import { useEffect, useState } from 'react'

import type { Focus } from '../../core/types'

const secondsUntil = (moment: string | null) =>
  moment ? Math.max(0, Math.round((new Date(moment).getTime() - Date.now()) / 1000)) : 0

/** The seconds left, looked at as often as they are shown. */
export function useRemaining(focus: Focus, everyMs = 1_000) {
  const [left, setLeft] = useState(() => secondsUntil(focus.ends_at))
  useEffect(() => {
    const look = () => setLeft(secondsUntil(focus.ends_at))
    look()
    if (!focus.ends_at) return undefined
    const timer = setInterval(look, everyMs)
    return () => clearInterval(timer)
  }, [focus.ends_at, everyMs])
  return left
}
