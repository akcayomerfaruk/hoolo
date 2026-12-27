import type { Word } from '../../core/types'

/** Today as the backend writes it, in local time. */
export const today = () => new Date().toLocaleDateString('sv-SE')

/** Words to ask today, the longest waiting first. Without a meaning there is nothing to ask. */
export const dueWords = (words: Word[], day = today()) =>
  words
    .filter((word) => word.meaning && word.due_on !== null && word.due_on <= day)
    .sort(
      (a, b) => (a.due_on ?? '').localeCompare(b.due_on ?? '') || a.stage - b.stage || a.id - b.id,
    )
