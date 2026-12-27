import { vi } from 'vitest'

import type { Payload } from '../core/client'
import type { GeneralSettings, ProviderOption, ProviderSettings } from '../core/types'

type Answer = Payload | ((payload: Payload) => Payload | null) | null

const option = (id: string, changes: Partial<ProviderOption> = {}): ProviderOption => ({
  id,
  label: id,
  description: '',
  status: 'ready',
  detail: '',
  can_select: true,
  selected: false,
  active: false,
  ...changes,
})

export const general: GeneralSettings = {
  language: 'tr',
  default_location: 'İstanbul',
  default_country: 'TR',
  default_coordinates: '41.01,28.95',
  ollama_model: 'llama3.2',
  ollama_base_url: 'http://127.0.0.1:11434',
  windows_voice: '',
  onboarding_completed: true,
  clipboard_history_enabled: false,
  screen_control_enabled: false,
  update_check_enabled: false,
  private_apps: 'Bitwarden',
  speaking_style: 'friendly',
  spotify_client_id: '',
  google_client_file: '',
}

export const providers: ProviderSettings = {
  configured: { llm: 'gemini_flash', stt: 'gemini', tts: 'windows' },
  active: { llm: 'gemini_flash', stt: 'gemini', tts: 'windows' },
  credentials: {
    gemini_api_key: { configured: true },
    spotify: {
      configured: false,
      connected: false,
      detail: '',
      redirect_uri: 'http://127.0.0.1:8555/spotify/callback',
    },
    google_workspace: {
      configured: false,
      credentials_ready: false,
      calendar_connected: false,
      gmail_connected: false,
    },
  },
  gemini_models: { primary: 'flash', fallbacks: ['lite'], active: 'flash' },
  gemini_live_models: {
    primary: 'live-a',
    fallbacks: ['live-b'],
    available: ['live-a', 'live-b'],
    auto_fallback: true,
  },
  alarm: { sound_enabled: true, snooze_minutes: 10 },
  groups: {
    llm: [
      option('gemini_flash', { selected: true }),
      option('ollama', { can_select: false, status: 'service_unavailable' }),
    ],
    stt: [option('gemini', { selected: true })],
    tts: [option('windows', { selected: true })],
  },
}

const conversation = (id: number, title: string, active = false) => ({
  id,
  title,
  started_at: '2026-12-20 09:00:00',
  ended_at: active ? null : '2026-12-20 10:00:00',
  summary: '',
  message_count: active ? 0 : 2,
  is_active: active,
})

/** Settings are remembered, as in the real backend. */
const keepGeneral = () => {
  let current = general
  return {
    'settings.general.get': () => ({ general: current }),
    'settings.general.update': (payload: Payload) => ({
      general: (current = { ...current, ...payload } as GeneralSettings),
    }),
  }
}

const defaults = (): Record<string, Answer> => ({
  ...keepGeneral(),
  'settings.providers.get': providers as unknown as Payload,
  'settings.security.get': { screen_capture_policy: 'ask', approval_required_for: [], tools: [] },
  'speech.options': {
    voices: [],
    models: [{ language: 'tr', size_mb: 35, installed: false, downloading: false }],
  },
  'conversation.history.list': {
    active_session_id: 1,
    sessions: [conversation(1, 'Yeni sohbet', true), conversation(2, 'Kapadokya')],
  },
  'conversation.history.get': (payload) => ({
    messages:
      payload.session_id === 2
        ? [
            {
              id: 1,
              role: 'user',
              content: 'Plan yap',
              tool_calls: null,
              created_at: '2026-12-20 09:00:00',
            },
            {
              id: 2,
              role: 'assistant',
              content: '**Göreme** ile başla',
              tool_calls: null,
              created_at: '2026-12-20 09:00:05',
            },
          ]
        : [],
  }),
  'conversation.resume': (payload) => ({ session_id: payload.session_id }),
  'conversation.new': { session_id: 3 },
  'automations.list': { automations: [], runs: [] },
  'jobs.list': { jobs: [] },
  'long_tasks.list': { jobs: [] },
  'notes.list': { notes: [] },
  'words.list': { words: [] },
  'focus.get': {
    focus: {
      phase: 'idle',
      goal: '',
      minutes: 25,
      break_minutes: 5,
      round: 0,
      rounds: 1,
      started_at: null,
      ends_at: null,
    },
  },
  'home.weather': { place: '', weather: null },
  'media.playing': { track: null },
  'screen.full': { full: false },
})

/** Plays the backend: answers requests, remembers them, and sends events on demand. */
export class FakeBackend {
  readonly sent: Array<{ type: string; payload: Payload }> = []
  readonly answers = defaults()
  accepts = true
  private sockets: FakeSocket[] = []

  install() {
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const backend = this
    vi.stubGlobal(
      'WebSocket',
      class extends FakeSocket {
        constructor() {
          super(backend)
          backend.sockets.push(this)
        }
      },
    )
    return this
  }

  get socket() {
    return this.sockets[this.sockets.length - 1]
  }

  get connections() {
    return this.sockets.length
  }

  receive(type: string, payload: Payload) {
    if (type === 'auth') {
      if (this.accepts) this.emit('auth.ok')
      else this.socket.end(1008)
      return
    }
    this.sent.push({ type, payload })
    const answer = this.answers[type]
    const result = typeof answer === 'function' ? answer(payload) : answer
    if (result)
      this.emit(typeof result.$type === 'string' ? result.$type : `${type}.result`, {
        ...result,
        request_id: payload.request_id,
      })
  }

  emit(type: string, payload: Payload = {}) {
    this.socket.onmessage?.({ data: JSON.stringify({ type, payload }) })
  }

  last(type: string) {
    return this.sent.filter((message) => message.type === type).at(-1)?.payload
  }
}

class FakeSocket {
  static readonly OPEN = 1
  readyState = 0
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null

  private readonly backend: FakeBackend

  constructor(backend: FakeBackend) {
    this.backend = backend
    queueMicrotask(() => {
      this.readyState = 1
      this.onopen?.()
    })
  }

  send(data: string) {
    const { type, payload } = JSON.parse(data) as { type: string; payload: Payload }
    queueMicrotask(() => this.backend.receive(type, payload))
  }

  end(code = 1006) {
    this.readyState = 3
    this.onclose?.({ code })
  }

  close() {
    this.end(1000)
  }
}

const preferences: DesktopPreferences = {
  background: false,
  launchAtLogin: false,
  quickEnabled: true,
  quickShortcut: 'Ctrl+Shift+Space',
  quickShortcutActive: true,
  petEnabled: true,
  petKind: 'logo',
  petSize: 'medium',
  petHideFullScreen: true,
  petShortcut: 'Alt+Shift+Space',
  petShortcutActive: true,
  petWords: true,
  textEnabled: true,
  textShortcut: 'Ctrl+Shift+Y',
  textShortcutActive: true,
  petPicture: null,
  snap: 'off',
  snapSensitivity: 'medium',
  callEnabled: false,
  callSensitivity: 'medium',
}

export const fakeDesktop = (changes: Partial<HooloDesktop> = {}): HooloDesktop => ({
  version: '1.0.0',
  country: 'TR',
  windowControl: vi.fn(),
  getConnection: vi.fn(async () => ({ url: 'ws://127.0.0.1:1/ws', token: 'token' })),
  openExternalUrl: vi.fn(async () => true),
  getPreferences: vi.fn(async () => preferences),
  setPreferences: vi.fn(async (change) => ({ ...preferences, ...change })),
  setLanguage: vi.fn(),
  chooseFile: vi.fn(async () => null),
  chooseFolder: vi.fn(async () => null),
  chooseBackupTarget: vi.fn(async () => null),
  saveText: vi.fn(async () => true),
  pathForFile: vi.fn(() => ''),
  openFolder: vi.fn(async () => undefined),
  exportTechnicalLogs: vi.fn(async () => ({ exported: false })),
  restart: vi.fn(async () => undefined),
  notify: vi.fn(),
  showMain: vi.fn(),
  hideQuick: vi.fn(),
  onNavigate: vi.fn(() => () => undefined),
  onQuickShown: vi.fn(() => () => undefined),
  onSeen: vi.fn(() => () => undefined),
  publishLive: vi.fn(),
  getLive: vi.fn(async () => null),
  onLive: vi.fn(() => () => undefined),
  askLive: vi.fn(),
  onLiveAction: vi.fn(() => () => undefined),
  callPet: vi.fn(),
  onLocked: vi.fn(() => () => undefined),
  onPetCalled: vi.fn(() => () => undefined),
  openPet: vi.fn(),
  onPetLayout: vi.fn(() => () => undefined),
  movePet: vi.fn(),
  showPetMenu: vi.fn(),
  setFullScreen: vi.fn(),
  allowPet: vi.fn(),
  choosePetPicture: vi.fn(async () => null),
  onPreferences: vi.fn(() => () => undefined),
  ...changes,
})
