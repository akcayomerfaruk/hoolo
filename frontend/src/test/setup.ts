import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

import { setLanguage } from '../i18n'

// jsdom has no layout.
Element.prototype.scrollTo = () => undefined
Element.prototype.scrollIntoView = () => undefined

// jsdom knows no popovers either: this opens and closes them like the browser does.
const openPopovers = new WeakSet<Element>()
const togglePopover = (element: HTMLElement, open: boolean) => {
  if (openPopovers.has(element) === open) return
  if (open) openPopovers.add(element)
  else openPopovers.delete(element)
  element.style.display = open ? 'block' : ''
  const tell = (name: string) =>
    element.dispatchEvent(
      Object.assign(new Event(name), {
        newState: open ? 'open' : 'closed',
        oldState: open ? 'closed' : 'open',
      }),
    )
  tell('beforetoggle')
  setTimeout(() => tell('toggle'))
}
HTMLElement.prototype.showPopover = function show() {
  togglePopover(this, true)
}
HTMLElement.prototype.hidePopover = function hide() {
  togglePopover(this, false)
}
document.addEventListener('click', (event) => {
  const target = (event.target as Element).closest('[popovertarget]')?.getAttribute('popovertarget')
  const panel = target && document.getElementById(target)
  if (panel) togglePopover(panel, !openPopovers.has(panel))
})

beforeEach(() => {
  localStorage.clear()
  setLanguage('tr')
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  window.hooloDesktop = undefined
})
