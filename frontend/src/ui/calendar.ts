export const pad = (value: number) => String(value).padStart(2, '0')
/** The local day as "2026-12-25". */
export const isoDay = (date: Date) =>
  `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
export const fromIso = (day: string) => new Date(`${day}T12:00:00`)
export const plusDays = (date: Date, days: number) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate() + days, 12)

/** Six weeks from the Monday on or before the first of the month. */
export const monthGrid = (month: Date) => {
  const first = new Date(month.getFullYear(), month.getMonth(), 1, 12)
  const monday = plusDays(first, -((first.getDay() + 6) % 7))
  return Array.from({ length: 42 }, (_, index) => plusDays(monday, index))
}
