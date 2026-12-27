import { fold } from '../core/fold'

const MOST = 6

/** Best matches first: those that start with what was written. */
export const matching = (options: readonly string[], text: string) => {
  const wanted = fold(text.trim())
  const starts = options.filter((option) => fold(option).startsWith(wanted))
  const contains = options.filter(
    (option) => !starts.includes(option) && fold(option).includes(wanted),
  )
  return [...starts, ...contains].slice(0, MOST)
}
