import { useEffect, useState } from 'react'

import type { FigureKind } from './Figure'

type Look = { kind: FigureKind; picture?: string | null }

/** A little longer than the greeting in companion.css. */
export const GREETING_MS = 1_700

/** The look that was shown before, for as long as the new one arrives and greets. */
export function useArrival({ kind, picture }: Look, alive: boolean): Look | null {
  const [shown, setShown] = useState<Look>({ kind, picture })
  const [leaving, setLeaving] = useState<Look | null>(null)
  if (shown.kind !== kind || shown.picture !== picture) {
    setShown({ kind, picture })
    if (alive && (shown.kind !== kind || kind === 'custom')) setLeaving(shown)
  }
  useEffect(() => {
    if (!leaving) return undefined
    const timer = setTimeout(() => setLeaving(null), GREETING_MS)
    return () => clearTimeout(timer)
  }, [leaving])
  return leaving
}
