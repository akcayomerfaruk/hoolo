/** When the companion may ask a word: rarely, by day, and with a good while in between. */

const STORAGE_KEY = 'hoolo.words.asked.v1'
const MOST_A_DAY = 3
const GAP_MS = 3 * 3_600_000
const FROM_HOUR = 9
const TO_HOUR = 22
const DAY_MS = 24 * 3_600_000

const asked = (): number[] => {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]')
    return Array.isArray(stored)
      ? stored.filter((moment): moment is number => typeof moment === 'number')
      : []
  } catch {
    return []
  }
}

export const mayAsk = (now = new Date()) => {
  const hour = now.getHours()
  if (hour < FROM_HOUR || hour >= TO_HOUR) return false
  // A moment in the future means that the clock was changed; it must not keep the words silent.
  const recent = asked().filter(
    (moment) => moment <= now.getTime() && now.getTime() - moment < DAY_MS,
  )
  const isToday = (moment: number) => new Date(moment).toDateString() === now.toDateString()
  return (
    recent.filter(isToday).length < MOST_A_DAY &&
    recent.every((moment) => now.getTime() - moment >= GAP_MS)
  )
}

/** Both windows read this, so it counts what was really shown. */
export const noteAsked = (now = Date.now()) =>
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify([...asked().filter((moment) => now - moment < DAY_MS), now]),
  )
