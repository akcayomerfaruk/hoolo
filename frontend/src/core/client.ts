import { createStore } from './store'

export type Payload = Record<string, unknown>
export type Listener = (payload: Payload, type: string) => void

export type ConnectionStatus = 'connecting' | 'online' | 'offline' | 'rejected'

/** A refusal from the backend whose text can be shown to the user. */
export class HooloError extends Error {
  readonly payload: Payload

  constructor(message: string, payload: Payload = {}) {
    super(message)
    this.name = 'HooloError'
    this.payload = payload
  }
}

type Pending = {
  resolve: (payload: Payload) => void
  reject: (error: Error) => void
  timer: ReturnType<typeof setTimeout>
}

type RequestOptions = { timeoutMs?: number; requestId?: string }

const DEFAULT_TIMEOUT_MS = 20_000
const MAX_RECONNECT_DELAY_MS = 15_000
const FAILURE = /\.(error|failed|cancelled)$/

const parse = (raw: string): { type: string; payload: Payload } | null => {
  try {
    const value = JSON.parse(raw) as { type?: unknown; payload?: unknown }
    if (typeof value?.type !== 'string') return null
    const payload =
      value.payload && typeof value.payload === 'object' ? (value.payload as Payload) : {}
    return { type: value.type, payload }
  } catch {
    return null
  }
}

/** The one connection to the local backend: signs in, reconnects, and matches answers to requests. */
export class HooloClient {
  readonly status = createStore<{ value: ConnectionStatus }>({ value: 'connecting' })

  private socket: WebSocket | null = null
  private pending = new Map<string, Pending>()
  private listeners = new Map<string, Set<Listener>>()
  /** What fills the pages when signed in; see `whenOnline`. */
  private loaders = new Set<() => void>()
  private attempts = 0
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined
  private stopped = true
  private generation = 0

  start() {
    if (!this.stopped) return
    this.stopped = false
    void this.connect()
  }

  stop() {
    this.stopped = true
    this.generation += 1
    clearTimeout(this.reconnectTimer)
    this.socket?.close()
    this.socket = null
    this.failPending()
    this.status.set({ value: 'connecting' })
  }

  /** Send a request and wait for its answer. */
  request<T = Payload>(
    type: string,
    payload: Payload = {},
    options: RequestOptions = {},
  ): Promise<T> {
    const requestId = options.requestId ?? crypto.randomUUID()
    return new Promise<T>((resolve, reject) => {
      if (!this.send(type, { request_id: requestId, ...payload })) {
        reject(new HooloError('offline'))
        return
      }
      const timer = setTimeout(() => {
        this.pending.delete(requestId)
        reject(new HooloError('timeout'))
      }, options.timeoutMs ?? DEFAULT_TIMEOUT_MS)
      this.pending.set(requestId, { resolve: resolve as (value: Payload) => void, reject, timer })
    })
  }

  /** Send a message that has no answer. */
  send(type: string, payload: Payload = {}): boolean {
    if (this.status.get().value !== 'online' || this.socket?.readyState !== WebSocket.OPEN)
      return false
    this.socket.send(JSON.stringify({ type, payload }))
    return true
  }

  on(types: string | string[], listener: Listener): () => void {
    const names = Array.isArray(types) ? types : [types]
    for (const name of names) {
      const known = this.listeners.get(name) ?? new Set<Listener>()
      known.add(listener)
      this.listeners.set(name, known)
    }
    return () => names.forEach((name) => this.listeners.get(name)?.delete(listener))
  }

  /** Run now if signed in, and again after every new sign-in. */
  whenOnline(action: () => void): () => void {
    if (this.status.get().value === 'online') action()
    let previous = this.status.get().value
    this.loaders.add(action)
    const stop = this.status.subscribe(() => {
      const { value } = this.status.get()
      if (value === 'online' && previous !== 'online') action()
      previous = value
    })
    return () => {
      this.loaders.delete(action)
      stop()
    }
  }

  /** Read everything again, for example because the backend now answers in another language. */
  refresh() {
    if (this.status.get().value === 'online') this.loaders.forEach((action) => action())
  }

  private async connect() {
    const generation = ++this.generation
    const connection = await this.address()
    if (this.stopped || generation !== this.generation) return
    const socket = new WebSocket(connection.url)
    this.socket = socket
    const current = () => generation === this.generation

    socket.onopen = () => {
      if (current())
        socket.send(JSON.stringify({ type: 'auth', payload: { token: connection.token } }))
    }
    socket.onmessage = (event) => {
      const message = current() ? parse(String(event.data)) : null
      if (!message) return
      if (message.type === 'auth.ok') {
        this.attempts = 0
        this.status.set({ value: 'online' })
        return
      }
      this.receive(message.type, message.payload)
    }
    socket.onclose = (event) => {
      if (!current()) return
      this.failPending()
      if (event.code === 1008 || event.code === 1011) {
        this.status.set({ value: 'rejected' })
        return
      }
      this.status.set({ value: 'offline' })
      const delay = Math.min(1000 * 2 ** this.attempts, MAX_RECONNECT_DELAY_MS)
      this.attempts += 1
      this.reconnectTimer = setTimeout(() => void this.connect(), delay)
    }
  }

  private async address() {
    const bridge = window.hooloDesktop
    if (bridge) return bridge.getConnection()
    // Only for working on the interface in a normal browser.
    return {
      url: import.meta.env.VITE_HOOLO_URL ?? 'ws://127.0.0.1:8555/ws',
      token: import.meta.env.VITE_HOOLO_TOKEN ?? '',
    }
  }

  private receive(type: string, payload: Payload) {
    const pending =
      typeof payload.request_id === 'string' ? this.pending.get(payload.request_id) : undefined
    if (pending) {
      this.pending.delete(String(payload.request_id))
      clearTimeout(pending.timer)
      if (FAILURE.test(type)) pending.reject(new HooloError(String(payload.message ?? ''), payload))
      else pending.resolve(payload)
    }
    this.listeners.get(type)?.forEach((listener) => listener(payload, type))
  }

  private failPending() {
    for (const { reject, timer } of this.pending.values()) {
      clearTimeout(timer)
      reject(new HooloError('offline'))
    }
    this.pending.clear()
  }
}

export const client = new HooloClient()
