import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { client } from '../../core/client'
import { settingsStore } from '../settings/store'
import { FakeBackend, providers } from '../../test/backend'
import { connectLive, live, liveStore } from './conversation'

type Callbacks = { onmessage: (message: unknown) => void; onclose: () => void }
const google = vi.hoisted(() => ({
  sent: [] as Array<Record<string, unknown>>,
  callbacks: null as unknown,
  connections: 0,
}))

vi.mock('@google/genai', () => ({
  GoogleGenAI: class {
    live = {
      connect: async ({ callbacks }: { callbacks: Callbacks }) => {
        google.callbacks = callbacks
        google.connections += 1
        return {
          sendRealtimeInput: (input: Record<string, unknown>) => google.sent.push(input),
          sendClientContent: () => undefined,
          close: () => undefined,
        }
      },
    }
  },
}))
vi.mock('./audio', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./audio')>()),
  Microphone: class {
    start = async () => undefined
    stop = async () => undefined
  },
  Speaker: class {
    play = () => undefined
    silence = () => undefined
    close = async () => undefined
  },
}))

let backend: FakeBackend
let disconnect: () => void
const pictures = () => google.sent.filter((input) => 'video' in input)
const callbacks = () => google.callbacks as Callbacks

beforeEach(async () => {
  vi.useFakeTimers()
  Object.assign(google, { sent: [], callbacks: null, connections: 0 })
  backend = new FakeBackend().install()
  backend.answers['live.session.token'] = {
    token: 'one-use',
    model: 'live-a',
    label: '',
    config: {},
  }
  backend.answers['screen.frame'] = (payload) => ({
    frame: payload.first ? { data: 'first', hidden: ['Bitwarden'] } : null,
  })
  disconnect = connectLive()
  client.start()
  await vi.waitFor(() => expect(client.status.get().value).toBe('online'))
  settingsStore.set({ providers })
})

afterEach(async () => {
  await live.stop()
  disconnect()
  client.stop()
  settingsStore.reset()
  vi.useRealTimers()
})

describe('seeing the screen', () => {
  it('starts only when asked and sends a picture only when something changed', async () => {
    await live.start()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(backend.last('screen.frame')).toBeUndefined()

    live.look(true)
    await vi.advanceTimersByTimeAsync(3_500)
    expect(pictures()).toEqual([{ video: { data: 'first', mimeType: 'image/jpeg' } }])
    expect(liveStore.get()).toMatchObject({ looking: true, hidden: ['Bitwarden'] })
    expect(
      backend.sent.filter((message) => message.type === 'screen.frame').length,
    ).toBeLessThanOrEqual(4)

    live.look(false)
    const asked = backend.sent.length
    await vi.advanceTimersByTimeAsync(5_000)
    expect(backend.sent).toHaveLength(asked)
  })

  it('stops with the conversation, while muted, and when the settings forbid it', async () => {
    live.look(true)
    expect(liveStore.get().looking).toBe(false)
    await live.start()
    backend.emit('live.screen.requested', { active: true })
    await vi.advanceTimersByTimeAsync(1_500)
    expect(liveStore.get().looking).toBe(true)

    await live.toggleMute()
    const asked = () => backend.sent.filter((message) => message.type === 'screen.frame').length
    const before = asked()
    await vi.advanceTimersByTimeAsync(4_000)
    expect(asked()).toBe(before)
    await live.toggleMute()

    backend.answers['screen.frame'] = { $type: 'screen.error', message: 'Kapalı' }
    await vi.advanceTimersByTimeAsync(2_000)
    expect(liveStore.get()).toMatchObject({ looking: false, state: 'LISTENING' })

    live.look(true)
    await live.stop()
    expect(liveStore.get()).toMatchObject({ looking: false, state: 'IDLE' })
  })

  it('shows the screen again after the connection was replaced', async () => {
    await live.start()
    live.look(true)
    await vi.advanceTimersByTimeAsync(2_500)
    callbacks().onclose()
    await vi.advanceTimersByTimeAsync(2_500)
    expect(google.connections).toBe(2)
    expect(pictures()).toHaveLength(2)
  })
})

describe('a conversation started from the corner', () => {
  it('ends when nobody speaks any more, but not in the middle of one', async () => {
    await live.start({ endWhenQuiet: true })
    await vi.advanceTimersByTimeAsync(40_000)
    callbacks().onmessage({ serverContent: { inputTranscription: { text: 'Bu ne demek?' } } })
    await vi.advanceTimersByTimeAsync(40_000)
    expect(liveStore.get().state).toBe('LISTENING')
    await vi.advanceTimersByTimeAsync(15_000)
    expect(liveStore.get().state).toBe('IDLE')
  })

  it('goes on in the main window', async () => {
    await live.start()
    await vi.advanceTimersByTimeAsync(300_000)
    expect(liveStore.get().state).toBe('LISTENING')
  })
})
