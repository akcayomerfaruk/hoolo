import { afterEach, expect, it, vi } from 'vitest'

import { changeTheme, setTheme, themeStore } from './theme'

afterEach(() => {
  Reflect.deleteProperty(document, 'startViewTransition')
})

it('fades into another theme, but not into the same one', () => {
  setTheme('harbor')
  const start = vi.fn((change: () => void) => {
    change()
    return { ready: Promise.resolve() }
  })
  Object.assign(document, { startViewTransition: start })
  changeTheme('harbor')
  expect(start).not.toHaveBeenCalled()
  changeTheme('forest')
  expect(start).toHaveBeenCalledOnce()
  expect(document.documentElement.dataset.theme).toBe('forest')
  expect(themeStore.get().theme).toBe('forest')
})

it('changes at once where fading is not possible', () => {
  changeTheme('aqua')
  expect(document.documentElement.dataset.theme).toBe('aqua')
})
