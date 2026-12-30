import { createStore } from '../core/store'
import type { Language } from '../core/types'
import { en } from './en'
import { tr } from './tr'

export type MessageKey = keyof typeof tr
type Values = Record<string, string | number>

const dictionaries: Record<Language, Record<MessageKey, string>> = { tr, en }
const STORAGE_KEY = 'hoolo.language'

const remembered = (): Language => {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'tr' || saved === 'en') return saved
  return navigator.language.toLowerCase().startsWith('tr') ? 'tr' : 'en'
}

export const languageStore = createStore<{ language: Language }>({ language: remembered() })

export const setLanguage = (language: Language) => {
  localStorage.setItem(STORAGE_KEY, language)
  document.documentElement.lang = language
  window.hooloDesktop?.setLanguage(language)
  if (languageStore.get().language !== language) languageStore.set({ language })
}

export const currentLanguage = () => languageStore.get().language

/** The text in the current language. `{name}` parts are filled from the values. */
export const t = (key: MessageKey, values?: Values): string => {
  const message = dictionaries[currentLanguage()][key]
  return values
    ? message.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ''))
    : message
}

/** What a tool is called for people. */
export const toolName = (name: string) => {
  const key = `tool.${name}`
  return key in tr ? t(key as MessageKey) : name.replaceAll('_', ' ')
}

const locale = () => (currentLanguage() === 'tr' ? 'tr-TR' : 'en-GB')

/** Building an Intl formatter is slow, using it is not. */
const reuse = <Options, Formatter>(build: (locale: string, options?: Options) => Formatter) => {
  const built = new Map<string, Formatter>()
  return (options?: Options) => {
    const key = `${locale()}${JSON.stringify(options)}`
    const formatter = built.get(key) ?? build(locale(), options)
    built.set(key, formatter)
    return formatter
  }
}

const dateFormat = reuse(
  (at, options?: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(at, options),
)
const numberFormat = reuse(
  (at, options?: Intl.NumberFormatOptions) => new Intl.NumberFormat(at, options),
)
const languageNames = reuse((at) => new Intl.DisplayNames([at], { type: 'language' }))

/** "en" becomes "İngilizce" or "English". */
export const languageName = (code: string) => {
  try {
    const name = languageNames().of(code) ?? code
    return name.charAt(0).toLocaleUpperCase(currentLanguage()) + name.slice(1)
  } catch {
    return code
  }
}

/** SQLite writes UTC without a marker; everything else is ISO. */
export const parseDate = (value: string) =>
  new Date(
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value) ? `${value.replace(' ', 'T')}Z` : value,
  )

export const formatTime = (value: string | Date) =>
  dateFormat({ hour: '2-digit', minute: '2-digit' }).format(
    typeof value === 'string' ? parseDate(value) : value,
  )

export const formatDate = (
  value: string | Date,
  options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'long' },
) => dateFormat(options).format(typeof value === 'string' ? parseDate(value) : value)

const startOfDay = (date: Date) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()

/** Whole days between today and the date; negative for the past. */
export const daysFromToday = (value: string | Date) => {
  const date = typeof value === 'string' ? parseDate(value) : value
  return Math.round((startOfDay(date) - startOfDay(new Date())) / 86_400_000)
}

export const formatDay = (value: string | Date) => {
  const days = daysFromToday(value)
  if (days === 0) return t('date.today')
  if (days === 1) return t('date.tomorrow')
  if (days === -1) return t('date.yesterday')
  return formatDate(value)
}

export const formatMoment = (value: string | Date) => `${formatDay(value)}, ${formatTime(value)}`

export const formatNumber = (value: number, options?: Intl.NumberFormatOptions) =>
  numberFormat(options).format(value)

/** 68 becomes "%68" in Turkish and "68%" in English. */
export const formatPercent = (value: number, digits = 0) =>
  formatNumber(value / 100, { style: 'percent', maximumFractionDigits: digits })

export const formatBytes = (bytes: number) => {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const exponent =
    bytes > 0 ? Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1) : 0
  return `${formatNumber(bytes / 1024 ** exponent, { maximumFractionDigits: exponent > 2 ? 1 : 0 })} ${units[exponent]}`
}
