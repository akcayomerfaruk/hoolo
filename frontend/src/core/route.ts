import { createStore } from './store'

export const PAGES = [
  'home',
  'chat',
  'automations',
  'computer',
  'notes',
  'words',
  'activity',
  'settings',
] as const
export type PageId = (typeof PAGES)[number]
export type Route = { page: PageId | 'live' | 'quick' | 'pet'; section: string }

const parse = (hash: string): Route => {
  const [page, section = ''] = hash.replace(/^#\/?/, '').split('/')
  const known = ['live', 'quick', 'pet'].includes(page) || PAGES.includes(page as PageId)
  return { page: known ? (page as Route['page']) : 'home', section }
}

export const routeStore = createStore<Route>(parse(window.location.hash))

window.addEventListener('hashchange', () => routeStore.set(parse(window.location.hash)))

export const navigate = (target: string) => {
  window.location.hash = target
  routeStore.set(parse(`#${target}`))
}
