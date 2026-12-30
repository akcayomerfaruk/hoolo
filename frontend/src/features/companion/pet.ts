import { useRef } from 'react'
import type { PointerEvent } from 'react'

import type { MessageKey } from '../../i18n'
import type { CompanionState } from './companion'
import type { Mood } from './Figure'

const DRAG_FROM = 4

export const RESTING: CompanionState = {
  state: 'IDLE',
  muted: false,
  error: null,
  looking: false,
  ear: false,
  recording: false,
  controlling: false,
}

const LIVE_MOODS: Partial<Record<CompanionState['state'], Mood>> = {
  LISTENING: 'listening',
  INTERRUPTED: 'listening',
  RESPONDING: 'speaking',
  CONNECTING: 'thinking',
  RECONNECTING: 'thinking',
  TOOL_RUNNING: 'thinking',
  ERROR: 'sad',
}

export const MOOD_TEXTS: Record<Mood, MessageKey> = {
  idle: 'pet.idle',
  listening: 'pet.listening',
  thinking: 'chat.thinking',
  speaking: 'live.responding',
  asking: 'pet.asking',
  happy: 'pet.saved',
  sad: 'live.error',
}

export type Pointed = { id: string | null; term: string; sentence: string; source: string }

export const isTalking = (live: CompanionState) => live.state !== 'IDLE' && live.state !== 'ERROR'

/** What the figure shows when several things happen at once: the first that is true. */
export const moodOf = (
  live: CompanionState,
  now: {
    asking: boolean
    happy: boolean
    listening: boolean
    working: boolean
    speaking: boolean
  },
): Mood => {
  if (now.asking) return 'asking'
  if (now.happy) return 'happy'
  if (isTalking(live)) return LIVE_MOODS[live.state] ?? 'listening'
  if (now.listening) return 'listening'
  if (now.working) return 'thinking'
  if (now.speaking) return 'speaking'
  return live.state === 'ERROR' ? 'sad' : 'idle'
}

/** Hold and move, or press. The window itself is moved by the desktop shell. */
export function useDragging(onPress: (times: number) => void) {
  const start = useRef<{ x: number; y: number } | null>(null)
  const moved = useRef(false)
  return {
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      if (event.button !== 0) return
      event.currentTarget.setPointerCapture?.(event.pointerId)
      start.current = { x: event.screenX, y: event.screenY }
      moved.current = false
    },
    onPointerMove: (event: PointerEvent<HTMLElement>) => {
      if (!start.current) return
      if (!moved.current) {
        if (
          Math.hypot(event.screenX - start.current.x, event.screenY - start.current.y) < DRAG_FROM
        )
          return
        moved.current = true
        window.hooloDesktop?.movePet('start')
      }
      window.hooloDesktop?.movePet('move')
    },
    onPointerUp: () => {
      if (start.current && moved.current) window.hooloDesktop?.movePet('end')
      start.current = null
    },
    onClick: (event: { detail: number }) => {
      if (!moved.current) onPress(event.detail)
      moved.current = false
    },
  }
}
