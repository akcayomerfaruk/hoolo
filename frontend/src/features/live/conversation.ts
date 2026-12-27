import type { LiveConnectConfig, LiveServerMessage, Session } from '@google/genai'

import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { LiveProvision, LiveState } from '../../core/types'
import { t } from '../../i18n'
import { errorText, toast } from '../../ui/feedback'
import { settingsStore } from '../settings/store'
import { bytesToBase64, floatToPcm16, INPUT_RATE, Microphone, resample, Speaker } from './audio'

const TOOL_TIMEOUT_MS = 180_000
const REMEMBERED_TURNS = 12
/** Google takes at most one picture a second. */
const LOOK_EVERY_MS = 1_000
/** A conversation started from the corner ends by itself when nobody speaks any more. */
const QUIET_MS = 45_000
const QUIET_WHILE_LOOKING_MS = 180_000
const END_COMMAND = /konuşmayı bitir|canlı konuşmayı kapat|end (the|this) (live )?conversation/
const MUTE_COMMAND =
  /mikrofonu kapat|(^|[\s,.])sus([\s,.!]|$)|mute (the|your|my) microphone|stop listening/

export type VoiceCommand = 'end' | 'mute' | null

export const voiceCommand = (spoken: string): VoiceCommand => {
  const text = spoken.toLocaleLowerCase('tr-TR').trim()
  if (END_COMMAND.test(text)) return 'end'
  return MUTE_COMMAND.test(text) ? 'mute' : null
}

type LiveStatus = {
  state: LiveState
  muted: boolean
  error: string | null
  /** Whether Hoolo sees the screen, and which private windows were covered in the last picture. */
  looking: boolean
  hidden: string[]
}

const RESTING = { muted: false, error: null, looking: false, hidden: [] }

export const liveStore = createStore<LiveStatus>({ state: 'IDLE', ...RESTING })
const { get, set } = liveStore

export const isLive = (state: LiveState) => state !== 'IDLE' && state !== 'ERROR'

type Turn = { role: 'user' | 'model'; text: string }

/** One spoken conversation with Gemini Live. The browser talks to Google; Hoolo runs the tools. */
class LiveConversation {
  private id: string | null = null
  private session: Session | null = null
  private microphone = new Microphone()
  private speaker = new Speaker()
  private running = false
  private reconnecting = false
  /** Messages of a connection that was replaced are ignored. */
  private generation = 0
  private tried = new Set<string>()
  private turns: Turn[] = []
  private turnId = crypto.randomUUID()
  private heard = ''
  private lastHeard = ''
  private said = ''
  private runningTools = 0
  /** Changes whenever looking starts or stops, so an old loop ends. */
  private view = 0
  private lastActivity = 0
  private quietTimer: ReturnType<typeof setInterval> | undefined

  /** `endWhenQuiet` is for a conversation the user cannot see on the screen. */
  async start({ endWhenQuiet = false } = {}) {
    if (this.running || client.status.get().value !== 'online') return
    client.send('agent.command', { command: 'pause' })
    this.id = crypto.randomUUID()
    this.turns = []
    this.tried.clear()
    this.running = true
    set(RESTING)
    this.lastActivity = Date.now()
    clearInterval(this.quietTimer)
    if (endWhenQuiet) this.quietTimer = setInterval(() => this.endIfQuiet(), 5_000)
    await this.connectAny()
  }

  async stop() {
    if (!this.running && !this.id) {
      set({ state: 'IDLE', ...RESTING })
      return
    }
    this.finish()
    this.saveTurn(false)
    await this.disconnect()
    await this.speaker.close()
    if (this.id) client.send('live.session.closed', { live_session_id: this.id })
    this.id = null
    set({ state: 'IDLE', ...RESTING })
  }

  /** Nothing is heard or seen from here on. */
  private finish() {
    this.running = false
    this.view += 1
    clearInterval(this.quietTimer)
  }

  private endIfQuiet() {
    const { state, looking } = get()
    const quiet = Date.now() - this.lastActivity > (looking ? QUIET_WHILE_LOOKING_MS : QUIET_MS)
    if (quiet && (state === 'LISTENING' || state === 'PAUSED')) void this.stop()
  }

  // ── The screen ──────────────────────────────────────────────────────────

  /** Send a picture whenever the screen changes, until this is turned off or the conversation ends. */
  look(active: boolean) {
    if (active === get().looking || (active && !this.running)) return
    this.view += 1
    set({ looking: active, hidden: [] })
    if (active) void this.keepLooking(this.view)
  }

  private async keepLooking(view: number) {
    let session: Session | null = null
    while (view === this.view) {
      const started = Date.now()
      const { muted } = get()
      if (this.session && !muted) {
        // A new connection has seen nothing yet.
        const first = session !== this.session
        try {
          const { frame } = await client.request<{
            frame: { data: string; hidden: string[] } | null
          }>('screen.frame', { first })
          if (view !== this.view) return
          if (frame && this.session && !get().muted) {
            this.session.sendRealtimeInput({ video: { data: frame.data, mimeType: 'image/jpeg' } })
            set({ hidden: frame.hidden })
          }
          if (this.session) ({ session } = this)
        } catch (error) {
          if (view !== this.view) return
          toast('error', errorText(error))
          this.look(false)
          return
        }
      }
      await new Promise((resolve) =>
        setTimeout(resolve, Math.max(100, LOOK_EVERY_MS - (Date.now() - started))),
      )
    }
  }

  async toggleMute() {
    if (!this.running) return
    if (get().muted) {
      set({ muted: false })
      await this.listen().catch((error) => this.fail(error))
      return
    }
    await this.mute()
  }

  sendText(text: string): boolean {
    const clean = text.trim()
    if (!clean || !this.session) return false
    this.lastActivity = Date.now()
    this.record('user', clean)
    this.lastHeard = clean
    this.turnId = crypto.randomUUID()
    this.session.sendClientContent({ turns: clean, turnComplete: true })
    set({ state: 'RESPONDING' })
    return true
  }

  // ── Connection ──────────────────────────────────────────────────────────

  /** Try the preferred model first, then the others if that is allowed. */
  private async connectAny() {
    const models = settingsStore.get().providers?.gemini_live_models
    const chain = models ? [models.primary, ...(models.auto_fallback ? models.fallbacks : [])] : []
    let failure: unknown = null
    for (const model of chain) {
      if (this.tried.has(model)) continue
      if (this.tried.size) toast('info', t('live.fallback'))
      set({ state: this.tried.size ? 'RECONNECTING' : 'CONNECTING' })
      this.tried.add(model)
      try {
        await this.connect(model)
        return
      } catch (error) {
        if (!this.running) return
        failure = error
        // Without a microphone every model fails the same way.
        if (error instanceof DOMException) break
      }
    }
    await this.fail(failure)
  }

  private async connect(model: string) {
    await this.disconnect()
    const generation = this.generation
    const provision = await client.request<LiveProvision>(
      'live.session.token',
      { model },
      { timeoutMs: 25_000 },
    )
    const { GoogleGenAI } = await import('@google/genai')
    const google = new GoogleGenAI({
      apiKey: provision.token,
      httpOptions: { apiVersion: 'v1beta' },
    })
    const current = () => this.running && generation === this.generation
    const session = await google.live.connect({
      model: provision.model,
      config: provision.config as LiveConnectConfig,
      callbacks: {
        onmessage: (message) => {
          if (current()) this.receive(message)
        },
        onerror: () => {
          if (current()) void this.lost()
        },
        onclose: () => {
          if (current()) void this.lost()
        },
      },
    })
    if (!current()) {
      session.close()
      throw new Error('cancelled')
    }
    this.session = session
    if (this.turns.length) {
      const turns = this.turns.map((turn) => ({ role: turn.role, parts: [{ text: turn.text }] }))
      session.sendClientContent({ turns, turnComplete: false })
    }
    if (get().muted) set({ state: 'PAUSED' })
    else await this.listen()
  }

  private async lost() {
    if (this.reconnecting) return
    this.reconnecting = true
    try {
      await this.connectAny()
    } finally {
      this.reconnecting = false
    }
  }

  private async disconnect() {
    this.generation += 1
    this.runningTools = 0
    this.speaker.silence()
    await this.microphone.stop()
    this.session?.close()
    this.session = null
  }

  private async fail(error: unknown) {
    this.finish()
    await this.disconnect()
    await this.speaker.close()
    set({
      ...RESTING,
      state: 'ERROR',
      error: error instanceof DOMException ? t('live.no_microphone') : errorText(error),
    })
  }

  // ── Microphone ──────────────────────────────────────────────────────────

  private async listen() {
    await this.microphone.start((samples, rate) => {
      const data = bytesToBase64(floatToPcm16(resample(samples, rate, INPUT_RATE)))
      this.session?.sendRealtimeInput({ audio: { data, mimeType: `audio/pcm;rate=${INPUT_RATE}` } })
    })
    set({ state: 'LISTENING' })
  }

  private async mute() {
    this.session?.sendRealtimeInput({ audioStreamEnd: true })
    set({ muted: true, state: 'PAUSED' })
    await this.microphone.stop()
  }

  // ── What was said ───────────────────────────────────────────────────────

  private record(role: 'user' | 'assistant', text: string, interrupted = false) {
    if (!text || !this.id) return
    this.turns = [
      ...this.turns,
      { role: role === 'user' ? ('user' as const) : ('model' as const), text },
    ].slice(-REMEMBERED_TURNS)
    client.send('live.transcript.append', {
      live_session_id: this.id,
      utterance_id: crypto.randomUUID(),
      role,
      content: text.slice(0, 8_000),
      interrupted,
    })
  }

  private saveTurn(interrupted: boolean) {
    const heard = this.heard.trim()
    this.record('user', heard)
    this.record('assistant', this.said.trim(), interrupted)
    this.heard = ''
    this.said = ''
    return heard
  }

  private receive(message: LiveServerMessage) {
    const content = message.serverContent
    if (content || message.toolCall) this.lastActivity = Date.now()
    if (content?.interrupted) {
      this.speaker.silence()
      this.saveTurn(true)
      set({ state: 'INTERRUPTED' })
    }
    const heard = content?.inputTranscription?.text
    if (heard) {
      if (!this.heard) this.turnId = crypto.randomUUID()
      this.heard += heard
      this.lastHeard = this.heard
    }
    this.said += content?.outputTranscription?.text ?? ''
    for (const part of content?.modelTurn?.parts ?? []) {
      if (!part.inlineData?.data) continue
      this.speaker.play(part.inlineData.data)
      set({ state: 'RESPONDING' })
    }
    if (content?.turnComplete) this.finishTurn(this.saveTurn(false))
    for (const call of message.toolCall?.functionCalls ?? []) {
      if (call.id && call.name) void this.runTool(call.id, call.name, call.args ?? {})
    }
  }

  private finishTurn(heard: string) {
    const command = voiceCommand(heard)
    if (command === 'end') void this.stop()
    else if (command === 'mute') void this.mute()
    else set({ state: get().muted ? 'PAUSED' : 'LISTENING' })
  }

  private async runTool(id: string, name: string, args: Record<string, unknown>) {
    const { generation } = this
    this.runningTools += 1
    set({ state: 'TOOL_RUNNING' })
    let response: Record<string, unknown>
    try {
      const { result } = await client.request<{ result?: string }>(
        'live.tool.execute',
        {
          live_session_id: this.id,
          turn_id: this.turnId,
          call_id: id,
          name,
          args,
          user_text: this.lastHeard.slice(0, 8_000),
        },
        { timeoutMs: TOOL_TIMEOUT_MS },
      )
      response = { output: result ?? '' }
    } catch (error) {
      response = { error: errorText(error) }
    }
    if (generation !== this.generation) return
    this.session?.sendToolResponse({ functionResponses: { id, name, response } })
    this.runningTools -= 1
    if (this.runningTools === 0) set({ state: 'RESPONDING' })
  }
}

export const live = new LiveConversation()

export const connectLive = () => {
  const stops = [
    client.status.subscribe(() => {
      if (client.status.get().value !== 'online' && isLive(get().state)) void live.stop()
    }),
    // The assistant asked and the user allowed it, or it was told to stop.
    client.on('live.screen.requested', (payload) => live.look(payload.active === true)),
  ]
  return () => {
    stops.forEach((stop) => stop())
    void live.stop()
  }
}
