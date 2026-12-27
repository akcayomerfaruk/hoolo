import { fold } from '../core/fold'

export type Choice = {
  id: string
  label: string
  /** Shown small behind the label, such as the province of a district. */
  hint?: string
  /** Other names, separated by commas; they are found but not shown. */
  names?: string
  /** Too many to browse, such as districts: they appear once the user searches. */
  onlyFound?: boolean
}

export type Searchable = { choice: Choice; label: string; names: string }

/** Nobody writes the marks in ‘Ewa Beach or Coeur d’Alene the way the list does. */
const plain = (text: string) => fold(text).replace(/['‘’ʻʼ`]/g, '')

/** Prepared once, because a country can have thousands of cities. */
export const searchable = (choices: readonly Choice[]): Searchable[] =>
  choices.map((choice) => ({
    choice,
    label: plain(choice.label),
    names: `,${plain(choice.names ?? '')},`,
  }))

/**
 * What starts with the written letters; "z" does not mean Azerbaijan. Only if nothing does,
 * other names ("germany" for Almanya) and later words ("zelanda" for Yeni Zelanda) count.
 */
export const search = (items: readonly Searchable[], text: string): Choice[] => {
  const wanted = plain(text.trim())
  const those = (fits: (item: Searchable) => boolean) =>
    items.filter(fits).map((item) => item.choice)
  if (!wanted) return those((item) => !item.choice.onlyFound)

  const isExact = (item: Searchable) => item.label === wanted || item.names.includes(`,${wanted},`)
  const found = [
    ...those(isExact),
    ...those((item) => !isExact(item) && item.label.startsWith(wanted)),
  ]
  if (found.length) return found
  const byOtherName = those((item) => item.names.includes(`,${wanted}`))
  return byOtherName.length ? byOtherName : those((item) => item.label.includes(` ${wanted}`))
}
