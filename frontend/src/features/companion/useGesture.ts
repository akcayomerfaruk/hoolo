import { useEffect, useState } from 'react'

import type { Mood } from './Figure'

type Gesture = 'blink' | 'stretch' | 'nod'

/** A little longer than the longest movement in companion.css. */
const GESTURE_MS = 900

const between = (from: number, to: number) => from + Math.random() * (to - from)

/** How long the figure rests, and what it does then. The other moods move all the time, but they are short. */
const RESTING: Partial<Record<Mood, { rest: () => number; gesture: () => Gesture }>> = {
  idle: {
    rest: () => between(4_000, 9_000),
    gesture: () => (Math.random() < 0.75 ? 'blink' : 'stretch'),
  },
  happy: { rest: () => between(7_000, 12_000), gesture: () => 'stretch' },
  listening: { rest: () => between(2_500, 4_500), gesture: () => 'nod' },
}

/** Now and then a short movement. Moving without a pause would draw the window again up to 144 times a second. */
export function useGesture(mood: Mood | undefined): Gesture | null {
  const [gesture, setGesture] = useState<Gesture | null>(null)
  const resting = mood && RESTING[mood]
  useEffect(() => {
    if (!resting) return undefined
    const timer = setTimeout(
      () => setGesture(gesture ? null : resting.gesture()),
      gesture ? GESTURE_MS : resting.rest(),
    )
    return () => clearTimeout(timer)
  }, [resting, gesture])
  return resting ? gesture : null
}
