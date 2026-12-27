import { createStore } from './store'

export const THEMES = [
  { id: 'harbor', swatches: ['#0c1420', '#2F578A', '#36ADA3', '#D0E7E6'] },
  { id: 'tide', swatches: ['#100b25', '#065084', '#0F828C', '#78B9B5'] },
  { id: 'lavender', swatches: ['#3b3f5f', '#9FA1FF', '#B5BAFF', '#AEE2FF'] },
  { id: 'forest', swatches: ['#2b4834', '#4F8B66', '#9BC59F', '#B9D8B9'] },
  { id: 'aqua', swatches: ['#0a383f', '#287E81', '#6FC2BD', '#93CCC7'] },
  { id: 'crimson', swatches: ['#610120', '#A50035', '#DC1858', '#F67A8E'] },
] as const

export type ThemeId = (typeof THEMES)[number]['id']

const STORAGE_KEY = 'hoolo.theme'
const isTheme = (value: string | null): value is ThemeId =>
  THEMES.some((theme) => theme.id === value)

const saved = localStorage.getItem(STORAGE_KEY)
export const themeStore = createStore<{ theme: ThemeId }>({
  theme: isTheme(saved) ? saved : 'harbor',
})

const show = (theme: ThemeId) => {
  document.documentElement.dataset.theme = theme
  themeStore.set({ theme })
}

export const setTheme = (theme: ThemeId) => {
  localStorage.setItem(STORAGE_KEY, theme)
  show(theme)
}

/** The old colours fade into the new ones; see `::view-transition` in base.css. */
export const changeTheme = (theme: ThemeId) => {
  if (theme === themeStore.get().theme) return
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  if (still || document.hidden || !document.startViewTransition) {
    setTheme(theme)
    return
  }
  const { ready } = document.startViewTransition(() => setTheme(theme))
  // A faster second click ends the first fade, and that is fine.
  ready.catch(() => undefined)
}

// Another Hoolo window (the quick window) follows the main one.
window.addEventListener('storage', (event) => {
  if (event.key === STORAGE_KEY && isTheme(event.newValue)) {
    show(event.newValue)
  }
})
