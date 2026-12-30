import { client } from '../../core/client'
import type { Payload } from '../../core/client'
import { createStore } from '../../core/store'
import type { AgentState, Conversation, StoredMessage } from '../../core/types'
import { t } from '../../i18n'
import { attempt, showError, toast } from '../../ui/feedback'

export type ChatMessage = {
  id: string
  sender: 'user' | 'hoolo' | 'tool' | 'error'
  text: string
  /** ISO or SQLite date. */
  at: string
  /** Names of the tools for a tool result, the error code for an error. */
  detail?: string
  interrupted?: boolean
  /** It was already readable while it was written, so it does not appear a second time. */
  written?: boolean
}

type Attachment = { key: string; name: string; id: string | null }

type ChatState = {
  sessions: Conversation[]
  activeId: number | null
  selectedId: number | null
  messages: ChatMessage[]
  /** The answer that is being written right now, as far as it has come. */
  partial: string
  loading: boolean
  switching: boolean
  temporary: boolean
  agentState: AgentState
  draft: string
  attachments: Attachment[]
  dictation: 'off' | 'listening' | 'finishing'
}

const initial: ChatState = {
  sessions: [],
  activeId: null,
  selectedId: null,
  messages: [],
  partial: '',
  loading: true,
  switching: false,
  temporary: false,
  agentState: 'PAUSED',
  draft: '',
  attachments: [],
  dictation: 'off',
}

export const chatStore = createStore<ChatState>(initial)
const { get, set } = chatStore

/** Tells this window's own questions from those typed in another one. */
const windowId = crypto.randomUUID()

const now = () => new Date().toISOString()
let localId = 0
const newId = (prefix: string) => `${prefix}-${++localId}`

const toChatMessages = (stored: StoredMessage[]): ChatMessage[] =>
  stored
    .filter((message) => message.content)
    .map((message) => ({
      id: String(message.id),
      sender: message.role === 'user' ? 'user' : message.role === 'system' ? 'tool' : 'hoolo',
      text: message.content,
      at: message.created_at,
      detail:
        message.role === 'system'
          ? message.tool_calls
              ?.map((call) => call.name)
              .filter(Boolean)
              .join(', ')
          : undefined,
      interrupted: Boolean(message.tool_calls?.some((call) => call.kind?.endsWith('interrupted'))),
    }))

const append = (message: Omit<ChatMessage, 'id' | 'at'> & { id?: string }) =>
  set((state) => ({
    messages: [
      ...state.messages,
      { at: now(), ...message, id: message.id ?? newId(message.sender) },
    ],
  }))

const isViewingActive = () => {
  const { temporary, selectedId, activeId } = get()
  return temporary || selectedId === activeId
}

// ── Conversations ─────────────────────────────────────────────────────────

const loadSessions = async () => {
  const result = await client.request<{
    active_session_id: number | null
    sessions: Conversation[]
  }>('conversation.history.list', { limit: 100 })
  set({ sessions: result.sessions, activeId: result.active_session_id })
}

const showSession = async (sessionId: number) => {
  set({ selectedId: sessionId, loading: true })
  try {
    const result = await client.request<{ messages: StoredMessage[] }>('conversation.history.get', {
      session_id: sessionId,
    })
    if (get().selectedId === sessionId)
      set({ messages: toChatMessages(result.messages), loading: false })
  } catch (error) {
    if (get().selectedId === sessionId) set({ loading: false })
    throw error
  }
}

export const openSession = (sessionId: number) => {
  // Leaving a temporary conversation for a saved one ends it.
  if (get().temporary) return attempt(() => resume(sessionId))
  return attempt(() => showSession(sessionId))
}

export const refresh = async () => {
  try {
    await loadSessions()
    const { temporary, selectedId, sessions, activeId } = get()
    if (temporary) return
    const target = sessions.some((session) => session.id === selectedId) ? selectedId : activeId
    if (target === null) set({ selectedId: null, messages: [], loading: false })
    else await showSession(target)
  } catch (error) {
    set({ loading: false })
    showError(error)
  }
}

const switchTo = async (type: string, payload: Payload, temporary: boolean) => {
  if (get().switching) return
  set({ switching: true })
  try {
    const result = await client.request<{ session_id?: number }>(type, payload)
    const sessionId = result.session_id ?? null
    set({
      temporary,
      activeId: sessionId,
      selectedId: sessionId,
      messages: [],
      partial: '',
      loading: false,
      attachments: [],
    })
    if (type === 'conversation.resume' && sessionId !== null) await showSession(sessionId)
    if (!temporary) await loadSessions()
  } finally {
    set({ switching: false })
  }
}

export const startConversation = () => attempt(() => switchTo('conversation.new', {}, false))
export const startTemporary = () => attempt(() => switchTo('conversation.temporary', {}, true))
const resume = (sessionId: number) =>
  switchTo('conversation.resume', { session_id: sessionId }, false)

export const deleteSession = (sessionId: number) =>
  attempt(async () => {
    await client.request('conversation.history.delete', { session_id: sessionId })
    if (get().selectedId === sessionId) set({ selectedId: null })
    await refresh()
  }, t('chat.deleted'))

export const clearHistory = () =>
  attempt(async () => {
    await client.request('conversation.history.clear')
    await refresh()
  }, t('chat.cleared'))

export const renameSession = (sessionId: number, title: string) =>
  attempt(async () => {
    const result = await client.request<{ title: string }>('conversation.history.rename', {
      session_id: sessionId,
      title,
    })
    set((state) => ({
      sessions: state.sessions.map((session) =>
        session.id === sessionId ? { ...session, title: result.title } : session,
      ),
    }))
  })

export const exportSession = (sessionId: number) =>
  attempt(async () => {
    const result = await client.request<{ filename: string; content: string }>(
      'conversation.history.export',
      { session_id: sessionId },
    )
    if (await window.hooloDesktop?.saveText(result.filename, result.content))
      toast('success', t('chat.exported'))
  })

export const searchSessions = async (query: string) =>
  (await client.request<{ sessions: Conversation[] }>('conversation.history.search', { query }))
    .sessions

// ── Messages ──────────────────────────────────────────────────────────────

export const sendMessage = async (content: string): Promise<boolean> => {
  const text = content.trim()
  const { attachments, agentState, selectedId } = get()
  if (!text || agentState === 'THINKING' || attachments.some((item) => item.id === null))
    return false
  try {
    // Writing in an earlier conversation continues it.
    if (!isViewingActive() && selectedId !== null) await resume(selectedId)
    const documentIds = attachments.map((item) => item.id as string)
    if (
      !client.send('message.user', { content: text, document_ids: documentIds, origin: windowId })
    ) {
      toast('error', t('error.offline'))
      return false
    }
    const names = attachments.map((item) => item.name).join(', ')
    append({ sender: 'user', text: names ? `${text}\n\n📎 ${names}` : text })
    set({ agentState: 'THINKING', attachments: [] })
    return true
  } catch (error) {
    showError(error)
    return false
  }
}

export const stopAnswer = () => client.send('agent.command', { command: 'cancel' })
export const stopSpeaking = () => client.send('agent.command', { command: 'stop_tts' })

export const addDocuments = (paths: string[]) =>
  Promise.all(
    paths.map(async (path) => {
      const key = newId('file')
      const name = path.split(/[\\/]/).pop() ?? path
      set((state) => ({ attachments: [...state.attachments, { key, name, id: null }] }))
      const remove = () =>
        set((state) => ({ attachments: state.attachments.filter((item) => item.key !== key) }))
      try {
        const { document } = await client.request<{ document: { id: string } }>(
          'documents.add',
          { path },
          { timeoutMs: 120_000 },
        )
        set((state) => ({
          attachments: state.attachments.map((item) =>
            item.key === key ? { ...item, id: document.id } : item,
          ),
        }))
      } catch (error) {
        remove()
        showError(error)
      }
    }),
  )

/** Something read from the screen that waits for the next question, in place of the one before. */
export const attachPointed = (item: Attachment) =>
  set((state) => ({
    attachments: [...state.attachments.filter((other) => !other.key.startsWith('pointed')), item],
  }))

export const removeDocument = (attachment: Attachment) => {
  set((state) => ({ attachments: state.attachments.filter((item) => item.key !== attachment.key) }))
  if (attachment.id)
    void client.request('documents.remove', { document_id: attachment.id }).catch(() => undefined)
}

// ── Dictation ─────────────────────────────────────────────────────────────

let sendWhenRecognised = false
/** Every window hears what was dictated; only the one that asked for it uses it. */
let awaitsTranscript = false

export const startDictation = ({ send = false } = {}) => {
  sendWhenRecognised = send
  awaitsTranscript = true
  if (client.send('agent.command', { command: 'resume' })) set({ dictation: 'listening' })
  else toast('error', t('error.offline'))
}

export const cancelDictation = () => {
  awaitsTranscript = false
  set({ dictation: 'off' })
  client.send('agent.command', { command: 'pause' })
}

export const finishDictation = (send: boolean) => {
  sendWhenRecognised = send
  set({ dictation: 'finishing' })
  client.send('agent.command', { command: 'finish_dictation' })
}

const onTranscript = (content: string) => {
  set({ dictation: 'off' })
  const spoken = content.trim()
  if (!spoken || !awaitsTranscript) return
  awaitsTranscript = false
  const draft = [get().draft.trim(), spoken].filter(Boolean).join(' ')
  set({ draft })
  if (sendWhenRecognised) void sendMessage(draft).then((sent) => sent && set({ draft: '' }))
}

// ── Events ────────────────────────────────────────────────────────────────

const belongsHere = ({ session_id }: Payload) =>
  isViewingActive() && (!session_id || session_id === get().activeId)

const onMessage = (sender: 'user' | 'hoolo') => (payload: Payload) => {
  if (payload.origin === windowId) return
  const text = String(payload.content ?? payload.text ?? '')
  if (text && belongsHere(payload)) {
    append({
      id: payload.message_id ? String(payload.message_id) : undefined,
      sender,
      text,
      interrupted: Boolean(payload.interrupted),
      written: sender === 'hoolo' && get().partial !== '',
    })
  }
  if (sender === 'hoolo') set({ partial: '' })
  if (sender === 'hoolo' && !get().temporary) void loadSessions().catch(() => undefined)
}

export const connectChat = () => {
  const stops = [
    client.whenOnline(() => void refresh()),
    client.on('message.user', onMessage('user')),
    client.on('message.assistant', onMessage('hoolo')),
    client.on('message.partial', (payload) => {
      if (belongsHere(payload)) set({ partial: String(payload.content ?? '') })
    }),
    client.on('message.system', (payload) => {
      const text = String(payload.content ?? '')
      if (payload.level === 'error')
        append({ sender: 'error', text, detail: String(payload.code ?? '') })
      else if (text) toast('info', text)
    }),
    client.on('agent.state_changed', (payload) => {
      const agentState = payload.state as AgentState
      set(agentState === 'THINKING' ? { agentState } : { agentState, partial: '' })
      if (agentState === 'PAUSED' && get().dictation === 'listening') set({ dictation: 'off' })
    }),
    client.on('system.snapshot', (payload) =>
      set({ agentState: payload.agent_state as AgentState }),
    ),
    client.on('conversation.session.changed', (payload) => {
      if (get().switching) return
      // Another window or the assistant itself changed the conversation.
      if (payload.temporary === true)
        set({
          temporary: true,
          activeId: null,
          selectedId: null,
          messages: [],
          partial: '',
          loading: false,
        })
      else if (payload.session_id) {
        set({
          temporary: false,
          activeId: payload.session_id as number,
          selectedId: payload.session_id as number,
        })
        void refresh()
      }
    }),
    client.on('stt.transcript', (payload) => onTranscript(String(payload.content ?? ''))),
    client.on('stt.no_input', (payload) => {
      set({ dictation: 'off' })
      if (awaitsTranscript)
        toast('info', t(payload.reason === 'silence' ? 'dictation.silence' : 'dictation.unclear'))
      awaitsTranscript = false
    }),
  ]
  return () => stops.forEach((stop) => stop())
}
