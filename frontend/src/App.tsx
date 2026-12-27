import { useEffect } from 'react'

import { client } from './core/client'
import { navigate, PAGES, routeStore } from './core/route'
import type { PageId } from './core/route'
import { actionFor, shortcutFromEvent } from './core/shortcuts'
import { AlarmDialog } from './features/activity/AlarmDialog'
import { ActivityPage } from './features/activity/ActivityPage'
import { activityStore, connectActivity } from './features/activity/store'
import { ToolActivity, ToolApprovalDialog } from './features/approvals/ToolDialogs'
import { connectTools } from './features/approvals/store'
import { AutomationsPage } from './features/automations/AutomationsPage'
import { connectAutomations } from './features/automations/store'
import { ChatPage } from './features/chat/ChatPage'
import { chatStore, connectChat, startConversation, startDictation } from './features/chat/store'
import { connectCompanion } from './features/companion/companion'
import { Figure } from './features/companion/Figure'
import { PetWindow } from './features/companion/PetWindow'
import { ComputerPage } from './features/computer/ComputerPage'
import { connectPower } from './features/computer/store'
import { connectControl } from './features/control/store'
import { connectFocus } from './features/focus/store'
import { HomePage } from './features/home/HomePage'
import { connectLive, live } from './features/live/conversation'
import { LivePage } from './features/live/LivePage'
import { NotesPage } from './features/notes/NotesPage'
import { connectNotes } from './features/notes/store'
import { Onboarding } from './features/onboarding/Onboarding'
import { QuickWindow } from './features/quick/QuickWindow'
import { connectRecording } from './features/recording/recording'
import { RecordingResult } from './features/recording/RecordingDialogs'
import { SettingsPage } from './features/settings/SettingsPage'
import { checkForUpdate, connectSettings, settingsStore } from './features/settings/store'
import { connectWords } from './features/words/store'
import { WordsPage } from './features/words/WordsPage'
import { languageStore, t } from './i18n'
import type { MessageKey } from './i18n'
import { TitleBar } from './TitleBar'
import { Icon } from './ui/Icon'
import type { IconName } from './ui/Icon'
import { toast } from './ui/feedback'
import { ToastCenter } from './ui/ToastCenter'
import { Tooltips } from './ui/Tooltips'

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

const PAGE_VIEWS = {
  home: HomePage,
  chat: ChatPage,
  automations: AutomationsPage,
  computer: ComputerPage,
  notes: NotesPage,
  words: WordsPage,
  activity: ActivityPage,
  settings: SettingsPage,
  live: LivePage,
}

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

function useBackend(small: boolean) {
  useEffect(() => {
    const stops = small
      ? [
          connectChat(),
          connectSettings(),
          connectTools(),
          connectFocus(false),
          connectControl(false),
        ]
      : [
          connectSettings(),
          connectFocus(),
          connectChat(),
          connectTools(),
          connectActivity(),
          connectAutomations(),
          connectNotes(),
          connectWords(),
          connectRecording(),
          connectControl(),
          connectPower(),
          connectLive(),
          connectCompanion(),
        ]
    client.start()
    return () => {
      stops.forEach((stop) => stop())
      client.stop()
    }
  }, [small])
}

function Navigation() {
  const page = routeStore.use((route) => route.page)
  const waiting = activityStore.use((state) =>
    state.tasks.some((task) => task.status === 'waiting_for_user'),
  )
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
            {id === 'activity' && waiting && (
              <i className="dot" role="img" aria-label={t('task.waiting')} />
            )}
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

function MainWindow() {
  const page = routeStore.use((route) => route.page)
  const onboarding = settingsStore.use((state) => state.general?.onboarding_completed === false)
  const generalLoaded = settingsStore.use((state) => state.general !== null)
  const View = PAGE_VIEWS[page === 'quick' || page === 'pet' ? 'chat' : page]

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

export function App() {
  const { page } = routeStore.get()
  const quick = page === 'quick'
  const pet = page === 'pet'
  const language = languageStore.use((state) => state.language)
  useBackend(quick || pet)
  return (
    <>
      {/* Every text is read again when the language changes. */}
      {quick ? (
        <QuickWindow key={language} />
      ) : pet ? (
        <PetWindow key={language} />
      ) : (
        <MainWindow key={language} />
      )}
      {!pet && <ToolApprovalDialog />}
      <ToastCenter />
      <Tooltips />
    </>
  )
}
