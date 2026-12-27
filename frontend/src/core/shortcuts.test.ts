import { describe, expect, it } from 'vitest'

import { fold } from './fold'
import { actionFor, DEFAULT_SHORTCUTS, setShortcuts, shortcutFromEvent } from './shortcuts'

const press = (key: string, modifiers: Partial<KeyboardEvent> = {}) =>
  shortcutFromEvent({
    key,
    ctrlKey: false,
    altKey: false,
    shiftKey: false,
    metaKey: false,
    ...modifiers,
  })

describe('shortcuts', () => {
  it('reads key combinations and ignores plain typing', () => {
    expect(press('k', { ctrlKey: true })).toBe('Ctrl+K')
    expect(press(' ', { ctrlKey: true, shiftKey: true })).toBe('Ctrl+Shift+Space')
    expect(press('F9')).toBe('F9')
    expect(press('a')).toBeNull()
    expect(press('Shift', { shiftKey: true })).toBeNull()
  })

  it('finds the action after the user changed its keys', () => {
    expect(actionFor('Ctrl+N')).toBe('newChat')
    setShortcuts({ ...DEFAULT_SHORTCUTS, newChat: 'Ctrl+Y' })
    expect(actionFor('Ctrl+N')).toBeNull()
    expect(actionFor('Ctrl+Y')).toBe('newChat')
    setShortcuts(DEFAULT_SHORTCUTS)
  })
})

it('searches without caring about Turkish letters or accents', () => {
  expect(fold('İSTANBUL')).toBe(fold('istanbul'))
  expect(fold('Isparta')).toBe(fold('ısparta'))
  expect(fold('Çağrı')).toBe('cagri')
})
