import { onDemand } from './ui/onDemand'

export const PAGE_VIEWS = {
  home: onDemand(() => import('./features/home/HomePage').then((file) => file.HomePage)),
  chat: onDemand(() => import('./features/chat/ChatPage').then((file) => file.ChatPage)),
  automations: onDemand(() =>
    import('./features/automations/AutomationsPage').then((file) => file.AutomationsPage),
  ),
  computer: onDemand(() =>
    import('./features/computer/ComputerPage').then((file) => file.ComputerPage),
  ),
  notes: onDemand(() => import('./features/notes/NotesPage').then((file) => file.NotesPage)),
  words: onDemand(() => import('./features/words/WordsPage').then((file) => file.WordsPage)),
  activity: onDemand(() =>
    import('./features/activity/ActivityPage').then((file) => file.ActivityPage),
  ),
  settings: onDemand(() =>
    import('./features/settings/SettingsPage').then((file) => file.SettingsPage),
  ),
  live: onDemand(() => import('./features/live/LivePage').then((file) => file.LivePage)),
}

export const Onboarding = onDemand(() =>
  import('./features/onboarding/Onboarding').then((file) => file.Onboarding),
)

const loadPages = () => Promise.all(Object.values(PAGE_VIEWS).map((page) => page.preload()))

/** The other pages are fetched once the first one is there, so that opening them takes no time. */
export const loadOtherPages = () => {
  const timer = setTimeout(() => void loadPages(), 1_000)
  return () => clearTimeout(timer)
}
