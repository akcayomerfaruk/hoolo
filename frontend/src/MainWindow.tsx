import { useEffect } from 'react'

import { client } from './core/client'
import { navigate, PAGES, routeStore } from './core/route'
import type { PageId } from './core/route'
import { actionFor, shortcutFromEvent } from './core/shortcuts'
import { AlarmDialog } from './features/activity/AlarmDialog'
import { connectActivity } from './features/activity/store'
import { ToolActivity } from './features/approvals/ToolDialogs'
import { connectTools } from './features/approvals/store'
import { connectAutomations } from './features/automations/store'
import { chatStore, connectChat, startConversation, startDictation } from './features/chat/store'
import { connectCompanion } from './features/companion/companion'
import { Figure } from './features/companion/Figure'
import { connectPower } from './features/computer/store'
import { connectControl } from './features/control/store'
import { connectFocus } from './features/focus/store'
import { connectLive, live } from './features/live/conversation'
import { connectNotes } from './features/notes/store'
import { connectRecording } from './features/recording/recording'
import { RecordingResult } from './features/recording/RecordingDialogs'
import { checkForUpdate, connectSettings, settingsStore } from './features/settings/store'
import { connectWords } from './features/words/store'
import { languageStore, t } from './i18n'
import type { MessageKey } from './i18n'
import { loadOtherPages, Onboarding, PAGE_VIEWS } from './pages'
import { TitleBar } from './TitleBar'
import { toast } from './ui/feedback'
import { Icon } from './ui/Icon'
import type { IconName } from './ui/Icon'
import { useBackend } from './useBackend'

const ICONS: Record<PageId, IconName> = {
  home: 'home',
  chat: 'chat',
  automations: 'bolt',
  computer: 'monitor',
  notes: 'note',
  words: 'book',
  activity: 'bell',
  settings: 'settings',
}

const CONNECTIONS = [
  connectSettings,
  connectFocus,
  connectChat,
  connectTools,
  connectActivity,
  connectAutomations,
  connectNotes,
  connectWords,
  connectRecording,
  connectControl,
  connectPower,
  connectLive,
  connectCompanion,
]

/** Ctrl+1 … Ctrl+8 open the pages, the other keys are chosen by the user. */
const onKeyDown = (event: KeyboardEvent) => {
  if (document.querySelector('.dialog') || event.repeat) return
  const page =
    event.ctrlKey && !event.shiftKey && !event.altKey ? PAGES[Number(event.key) - 1] : undefined
  const action = actionFor(shortcutFromEvent(event))
  if (!page && !action) return
  event.preventDefault()
  if (page) navigate(page)
  else if (action === 'settings') navigate('settings')
  else {
    navigate('chat')
    if (action === 'newChat') void startConversation()
    if (action === 'dictate' && chatStore.get().dictation === 'off') startDictation()
    if (action === 'search')
      requestAnimationFrame(() =>
        document.querySelector<HTMLInputElement>('.sessions input[type="search"]')?.focus(),
      )
  }
}

const announceUpdate = async () => {
  if (!settingsStore.get().general?.update_check_enabled) return
  const update = await checkForUpdate().catch(() => null)
  if (update?.available && update.url) {
    const { url } = update
    toast('info', t('about.available', { version: update.latest ?? '' }), {
      label: t('about.open_release'),
      run: () => void window.hooloDesktop?.openExternalUrl(url),
    })
  }
}

function Navigation() {
  const page = routeStore.use((route) => route.page)
  return (
    <nav className="navigation" aria-label={t('nav.label')}>
      {PAGES.map((id) => {
        const label = t(`nav.${id}` as MessageKey)
        return (
          <button
            type="button"
            key={id}
            aria-current={page === id || (id === 'chat' && page === 'live') ? 'page' : undefined}
            onClick={() => navigate(id)}
          >
            <span>
              <Icon name={ICONS[id]} size={21} />
            </span>
            <span>{label}</span>
          </button>
        )
      })}
    </nav>
  )
}

/** The first seconds, until it is known whether Hoolo has to be set up. */
function Starting() {
  const rejected = client.status.use((state) => state.value === 'rejected')
  return (
    <main className="starting">
      <Figure kind="logo" mood={rejected ? 'sad' : 'thinking'} />
      <p role="status">{t(rejected ? 'connection.rejected' : 'connection.connecting')}</p>
    </main>
  )
}

function Layout() {
  const page = routeStore.use((route) => route.page)
  const onboarding = settingsStore.use((state) => state.general?.onboarding_completed === false)
  const generalLoaded = settingsStore.use((state) => state.general !== null)
  const View = PAGE_VIEWS[page === 'quick' || page === 'pet' ? 'chat' : page]
  useEffect(loadOtherPages, [])

  useEffect(() => {
    window.addEventListener('keydown', onKeyDown)
    const stop = window.hooloDesktop?.onNavigate(navigate)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      stop?.()
    }
  }, [])

  useEffect(() => {
    if (generalLoaded) void announceUpdate()
  }, [generalLoaded])

  useEffect(() => {
    // The spoken conversation goes on while reading other pages, but not into the setup.
    if (onboarding) void live.stop()
  }, [onboarding])

  return (
    <div className="app">
      <TitleBar />
      {!generalLoaded ? (
        <Starting />
      ) : onboarding ? (
        <main className="app-main">
          <Onboarding />
        </main>
      ) : (
        <div className="app-body">
          <Navigation />
          <main className="app-main">
            <View />
          </main>
        </div>
      )}
      <AlarmDialog />
      <RecordingResult />
      <ToolActivity />
    </div>
  )
}

export function MainWindow() {
  const language = languageStore.use((state) => state.language)
  useBackend(CONNECTIONS)
  // Every text is read again when the language changes.
  return <Layout key={language} />
}
