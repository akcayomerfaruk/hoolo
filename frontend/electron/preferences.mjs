/** Choices that belong to this computer and not to the user's data. */
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'

export const DEFAULT_PREFERENCES = Object.freeze({
  language: 'tr',
  background: false,
  launchAtLogin: false,
  quickEnabled: true,
  quickShortcut: 'Ctrl+Shift+Space',
  backgroundExplained: false,
  window: null,
  petEnabled: true,
  petKind: 'logo',
  petSize: 'medium',
  /** Where the user put it: the middle of the figure on the screen. */
  petPlace: null,
  petHideFullScreen: true,
  petShortcut: 'Alt+Shift+Space',
  /** The figure asks a saved word now and then. */
  petWords: true,
  textEnabled: true,
  textShortcut: 'Ctrl+Shift+Y',
  snap: 'off',
  snapSensitivity: 'medium',
  callEnabled: false,
  callSensitivity: 'medium',
})

export const PET_KINDS = ['logo', 'cat', 'owl', 'robot', 'custom']
export const PET_SIZES = ['small', 'medium', 'large']

const isShortcut = (value) =>
  typeof value === 'string' &&
  value.length <= 40 &&
  /^(?:(?:Ctrl|Alt|Shift)\+)+\S+$|^F\d{1,2}$/.test(value)

const isBounds = (value) =>
  Boolean(value) &&
  ['x', 'y', 'width', 'height'].every((key) => Number.isInteger(value[key])) &&
  typeof value.maximized === 'boolean'

const isOneOf =
  (...values) =>
  (value) =>
    values.includes(value)

const isPlace = (value) =>
  value === null || (Boolean(value) && ['x', 'y'].every((key) => Number.isInteger(value[key])))

const CHECKS = {
  language: (value) => value === 'tr' || value === 'en',
  background: (value) => typeof value === 'boolean',
  launchAtLogin: (value) => typeof value === 'boolean',
  quickEnabled: (value) => typeof value === 'boolean',
  quickShortcut: isShortcut,
  backgroundExplained: (value) => typeof value === 'boolean',
  window: isBounds,
  petEnabled: (value) => typeof value === 'boolean',
  petKind: isOneOf(...PET_KINDS),
  petSize: isOneOf(...PET_SIZES),
  petPlace: isPlace,
  petHideFullScreen: (value) => typeof value === 'boolean',
  petShortcut: isShortcut,
  petWords: (value) => typeof value === 'boolean',
  textEnabled: (value) => typeof value === 'boolean',
  textShortcut: isShortcut,
  snap: isOneOf('off', 'single', 'double'),
  snapSensitivity: isOneOf('low', 'medium', 'high'),
  callEnabled: (value) => typeof value === 'boolean',
  callSensitivity: isOneOf('low', 'medium', 'high'),
}

/** Keep what is valid; anything unknown or damaged falls back. */
export const mergePreferences = (current, changes) => {
  const valid = Object.entries(changes && typeof changes === 'object' ? changes : {}).filter(
    ([key, value]) => CHECKS[key]?.(value),
  )
  return { ...current, ...Object.fromEntries(valid) }
}

export class Preferences {
  #file
  #values

  constructor(directory, language) {
    this.#file = path.join(directory, 'preferences.json')
    this.#values = mergePreferences(
      { ...DEFAULT_PREFERENCES, language: language === 'tr' ? 'tr' : 'en' },
      this.#read(),
    )
  }

  get values() {
    return this.#values
  }

  /** Change without writing yet, for example while something is being dragged. */
  hold(changes) {
    this.#values = mergePreferences(this.#values, changes)
  }

  update(changes) {
    this.hold(changes)
    mkdirSync(path.dirname(this.#file), { recursive: true })
    // Written beside the old file first, so a power cut cannot leave half a file.
    writeFileSync(`${this.#file}.tmp`, JSON.stringify(this.#values, null, 2), 'utf8')
    renameSync(`${this.#file}.tmp`, this.#file)
    return this.#values
  }

  forget() {
    rmSync(this.#file, { force: true })
    this.#values = { ...DEFAULT_PREFERENCES, language: this.#values.language }
  }

  #read() {
    try {
      return existsSync(this.#file) ? JSON.parse(readFileSync(this.#file, 'utf8')) : {}
    } catch {
      return {}
    }
  }
}
