import { createStore } from './store'

export type ShortcutAction = 'newChat' | 'search' | 'dictate' | 'settings'

export const DEFAULT_SHORTCUTS: Record<ShortcutAction, string> = {
  newChat: 'Ctrl+N',
  search: 'Ctrl+K',
  dictate: 'Ctrl+M',
  settings: 'Ctrl+,',
}

const STORAGE_KEY = 'hoolo.shortcuts.v2'

/** "Ctrl+Shift+K", or null while only modifier keys are down. */
export const shortcutFromEvent = (
  event: Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'altKey' | 'shiftKey' | 'metaKey'>,
): string | null => {
  if (['Control', 'Shift', 'Alt', 'Meta', 'AltGraph'].includes(event.key)) return null
  const isFunctionKey = /^F\d{1,2}$/.test(event.key)
  if (!event.ctrlKey && !event.altKey && !isFunctionKey) return null
  const key =
    event.key === ' ' ? 'Space' : event.key.length === 1 ? event.key.toUpperCase() : event.key
  return [event.ctrlKey && 'Ctrl', event.altKey && 'Alt', event.shiftKey && 'Shift', key]
    .filter(Boolean)
    .join('+')
}

const load = (): Record<ShortcutAction, string> => {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Record<string, unknown>
    const known = Object.keys(DEFAULT_SHORTCUTS).filter(
      (action) => typeof stored[action] === 'string',
    )
    return {
      ...DEFAULT_SHORTCUTS,
      ...Object.fromEntries(known.map((action) => [action, stored[action] as string])),
    }
  } catch {
    return DEFAULT_SHORTCUTS
  }
}

export const shortcutStore = createStore<{ shortcuts: Record<ShortcutAction, string> }>({
  shortcuts: load(),
})

export const setShortcuts = (shortcuts: Record<ShortcutAction, string>) => {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(shortcuts))
  shortcutStore.set({ shortcuts })
}

export const actionFor = (shortcut: string | null): ShortcutAction | null => {
  const entries = Object.entries(shortcutStore.get().shortcuts) as Array<[ShortcutAction, string]>
  return entries.find(([, binding]) => binding === shortcut)?.[0] ?? null
}
