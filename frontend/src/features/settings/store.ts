import { client } from '../../core/client'
import type { Payload } from '../../core/client'
import { createStore } from '../../core/store'
import type {
  GeneralSettings,
  Language,
  ProviderKind,
  ProviderSettings,
  SecuritySettings,
  SpeechModel,
  SystemSnapshot,
  Voice,
} from '../../core/types'
import { setLanguage, t } from '../../i18n'
import { attempt, showError, toast } from '../../ui/feedback'

type SettingsState = {
  general: GeneralSettings | null
  providers: ProviderSettings | null
  security: SecuritySettings | null
  voices: Voice[]
  models: SpeechModel[]
  /** Percent of the running download per language. */
  downloads: Partial<Record<Language, number>>
  system: SystemSnapshot | null
  voiceReply: boolean
  desktop: DesktopPreferences | null
}

export const settingsStore = createStore<SettingsState>({
  general: null,
  providers: null,
  security: null,
  voices: [],
  models: [],
  downloads: {},
  system: null,
  voiceReply: true,
  desktop: null,
})
const { get, set } = settingsStore

const applyGeneral = (general: GeneralSettings) => {
  setLanguage(general.language)
  set({ general })
}

const providersFrom = (payload: Payload) => payload as unknown as ProviderSettings

/** Counts the changes, so that an answer from before the newest one is not shown. */
let generalChanges = 0

export const loadGeneral = async () => {
  const change = generalChanges
  const { general } = await client.request<{ general: GeneralSettings }>('settings.general.get')
  if (change === generalChanges) applyGeneral(general)
}

/** `look` searches for Ollama again; otherwise the last answer is used. */
export const loadProviders = async (look = false) =>
  set({ providers: providersFrom(await client.request('settings.providers.get', { look })) })

const loadSecurity = async () =>
  set({ security: await client.request<SecuritySettings>('settings.security.get') })

export const loadSpeech = async () => {
  const { voices, models } = await client.request<{ voices: Voice[]; models: SpeechModel[] }>(
    'speech.options',
  )
  set({ voices, models })
}

export const updateGeneral = (
  changes: Partial<GeneralSettings> & { google_calendar_creds?: string },
) =>
  attempt(async () => {
    const change = ++generalChanges
    const before = get().general
    // The texts are already here, so a new language does not wait for the backend.
    if (changes.language && before) applyGeneral({ ...before, language: changes.language })
    try {
      const { general } = await client.request<{ general: GeneralSettings }>(
        'settings.general.update',
        changes,
      )
      if (change !== generalChanges) return true
      applyGeneral(general)
    } catch (error) {
      if (change === generalChanges) {
        if (before) applyGeneral(before)
        void loadGeneral().catch(() => undefined)
      }
      throw error
    }
    if (changes.language) client.refresh()
    return true
  })

/** Every provider request answers with the complete new state. */
const change = (type: string, payload: Payload, success?: string) =>
  attempt(async () => {
    set({ providers: providersFrom(await client.request(type, payload)) })
    return true
  }, success)

export const selectProvider = (kind: ProviderKind, id: string) => {
  const configured = get().providers?.configured
  return (
    configured &&
    change(
      'settings.providers.update',
      { selections: { ...configured, [kind]: id } },
      t('settings.saved'),
    )
  )
}

export const saveCredential = (name: 'gemini_api_key' | 'spotify_client_secret', value: string) =>
  change(
    'settings.credentials.update',
    { name, value },
    t(value ? 'settings.key_saved' : 'settings.key_removed'),
  )

/** Ask the service itself; throws with the reason when the key does not work. */
export const testCredential = async (value: string) =>
  client.request(
    'settings.credentials.test',
    { name: 'gemini_api_key', value },
    { timeoutMs: 30_000 },
  )

export const saveModelOrder = (order: string[]) =>
  change(
    'settings.gemini_models.update',
    { primary: order[0], fallbacks: order.slice(1) },
    t('settings.saved'),
  )

export const saveLiveModel = (primary: string, autoFallback: boolean) => {
  const available = get().providers?.gemini_live_models.available ?? []
  const fallbacks = available.filter((model) => model !== primary)
  return change(
    'settings.gemini_live.update',
    { primary, fallbacks, auto_fallback: autoFallback },
    t('settings.saved'),
  )
}

export const saveAlarmPreferences = (soundEnabled: boolean, snoozeMinutes: number) =>
  change('settings.alarm.update', { sound_enabled: soundEnabled, snooze_minutes: snoozeMinutes })

export const saveScreenPolicy = (policy: 'ask' | 'deny') =>
  attempt(async () =>
    set({
      security: await client.request<SecuritySettings>('settings.security.update', {
        screen_capture_policy: policy,
      }),
    }),
  )

export const setVoiceReply = (enabled: boolean) => {
  if (client.send('agent.command', { command: 'voice_reply', enabled }))
    set({ voiceReply: enabled })
}

// ── Speech ────────────────────────────────────────────────────────────────

const setModels = (models: unknown, language: unknown) => {
  const downloads = { ...get().downloads }
  delete downloads[language as Language]
  set({ downloads, ...(Array.isArray(models) ? { models: models as SpeechModel[] } : {}) })
}

export const downloadModel = (language: Language) => {
  set((state) => ({ downloads: { ...state.downloads, [language]: 0 } }))
  if (!client.send('speech.model.download', { request_id: crypto.randomUUID(), language })) {
    setModels(null, language)
    toast('error', t('error.offline'))
  }
}

export const cancelModelDownload = (language: Language) =>
  client.send('speech.model.cancel', { request_id: crypto.randomUUID(), language })

export const deleteModel = (language: Language) =>
  attempt(() => client.request('speech.model.delete', { language }), t('voice.model_deleted'))

export const previewVoice = (voiceId: string) =>
  attempt(() =>
    client.request('speech.voice.preview', { voice_id: voiceId }, { timeoutMs: 40_000 }),
  )

// ── Accounts ──────────────────────────────────────────────────────────────

export const connectSpotify = (chooseAccount = false) =>
  attempt(async () => {
    const { url } = await client.request<{ url: string }>('spotify.auth.start', {
      force_dialog: chooseAccount,
    })
    await window.hooloDesktop?.openExternalUrl(url)
    toast('info', t('accounts.continue_in_browser'))
  })

export const connectGoogle = (service: 'calendar' | 'gmail') => {
  toast('info', t('accounts.continue_in_browser'))
  return attempt(async () => {
    const payload = await client.request(
      'connections.google.start',
      { service },
      { timeoutMs: 200_000 },
    )
    set({ providers: providersFrom(payload) })
  }, t('accounts.connected'))
}

export const disconnect = (service: 'calendar' | 'gmail' | 'spotify') =>
  change('connections.remove', { service }, t('accounts.removed'))

// ── The window itself ─────────────────────────────────────────────────────

export const loadDesktop = async () => {
  const desktop = await window.hooloDesktop?.getPreferences()
  if (desktop) set({ desktop })
}

export const updateDesktop = async (changes: Partial<DesktopPreferences>) => {
  const desktop = await window.hooloDesktop?.setPreferences(changes)
  if (!desktop) return
  set({ desktop })
  if (desktop.petEnabled && !desktop.petShortcutActive && changes.petShortcut)
    toast('error', t('quick.shortcut_taken', { shortcut: desktop.petShortcut }))
  if (
    desktop.petEnabled &&
    desktop.textEnabled &&
    !desktop.textShortcutActive &&
    (changes.textShortcut || changes.textEnabled)
  )
    toast('error', t('quick.shortcut_taken', { shortcut: desktop.textShortcut }))
  if (desktop.quickEnabled && !desktop.quickShortcutActive)
    toast('error', t('quick.shortcut_taken', { shortcut: desktop.quickShortcut }))
}

export type UpdateInfo = {
  current: string
  latest: string | null
  available: boolean
  url: string | null
}

export const checkForUpdate = () => client.request<UpdateInfo>('update.check')

// ── Events ────────────────────────────────────────────────────────────────

const loadEverything = async () => {
  try {
    await Promise.all([loadGeneral(), loadProviders(), loadSecurity(), loadSpeech()])
    client.send('system.snapshot')
  } catch (error) {
    showError(error)
  }
}

export const connectSettings = () => {
  const stops = [
    client.whenOnline(() => void loadEverything()),
    client.on(['settings.providers.changed', 'spotify.auth.updated'], (payload, type) => {
      set({ providers: providersFrom(payload) })
      if (type === 'spotify.auth.updated') toast('success', t('accounts.connected'))
    }),
    client.on(
      'spotify.auth.error',
      (payload) =>
        payload.request_id === undefined && toast('error', String(payload.message ?? '')),
    ),
    client.on('settings.providers.applied', () => void loadProviders().catch(() => undefined)),
    client.on('gemini.model.active', (payload) =>
      set((state) => ({
        providers: state.providers && {
          ...state.providers,
          gemini_models: { ...state.providers.gemini_models, active: String(payload.model) },
        },
      })),
    ),
    client.on('speech.model.progress', (payload) =>
      set((state) => ({
        downloads: { ...state.downloads, [payload.language as Language]: Number(payload.percent) },
      })),
    ),
    client.on(
      ['speech.model.ready', 'speech.model.cancelled', 'speech.model.deleted'],
      (payload, type) => {
        setModels(payload.models, payload.language)
        if (type === 'speech.model.ready') toast('success', t('voice.model_ready'))
      },
    ),
    client.on('speech.error', (payload) => {
      if (!payload.language) return
      setModels(null, payload.language)
      toast('error', String(payload.message ?? ''))
    }),
    client.on('system.snapshot', (payload) => {
      const system = payload as unknown as SystemSnapshot
      set({ system, voiceReply: system.voice_reply_enabled })
    }),
    client.on(
      'agent.state_changed',
      (payload) =>
        typeof payload.voice_reply_enabled === 'boolean' &&
        set({ voiceReply: payload.voice_reply_enabled }),
    ),
  ]
  const stopPreferences = window.hooloDesktop?.onPreferences((desktop) => set({ desktop }))
  if (stopPreferences) stops.push(stopPreferences)
  void loadDesktop()
  return () => stops.forEach((stop) => stop())
}
