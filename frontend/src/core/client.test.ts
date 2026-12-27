import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeBackend } from '../test/backend'
import { HooloClient } from './client'

let backend: FakeBackend
let client: HooloClient

const online = () => vi.waitFor(() => expect(client.status.get().value).toBe('online'))

beforeEach(() => {
  backend = new FakeBackend().install()
  client = new HooloClient()
})
afterEach(() => client.stop())

describe('HooloClient', () => {
  it('matches each answer to its own request', async () => {
    client.start()
    await online()
    const answers = await Promise.all([
      client.request<{ general: { language: string } }>('settings.general.get'),
      client.request<{ session_id: number }>('conversation.new'),
    ])
    expect(answers[0].general.language).toBe('tr')
    expect(answers[1].session_id).toBe(3)
  })

  it('turns a refusal into an error with the text of the backend', async () => {
    backend.answers['notes.save'] = { $type: 'notes.error', message: 'Başlık boş olamaz.' }
    client.start()
    await online()
    await expect(client.request('notes.save')).rejects.toThrow('Başlık boş olamaz.')
  })

  it('refuses requests while offline and gives up after the time limit', async () => {
    await expect(client.request('notes.list')).rejects.toThrow('offline')
    client.start()
    await online()
    await expect(client.request('never.answered', {}, { timeoutMs: 10 })).rejects.toThrow('timeout')
  })

  it('fails what was waiting when the connection breaks, then connects again', async () => {
    vi.useFakeTimers()
    client.start()
    await vi.advanceTimersByTimeAsync(1)
    expect(client.status.get().value).toBe('online')
    const signedIn = vi.fn()
    client.whenOnline(signedIn)
    const waiting = client.request('never.answered')
    const failure = expect(waiting).rejects.toThrow('offline')
    backend.socket.end()
    await failure
    expect(client.status.get().value).toBe('offline')
    await vi.advanceTimersByTimeAsync(1_001)
    expect(client.status.get().value).toBe('online')
    expect(backend.connections).toBe(2)
    expect(signedIn).toHaveBeenCalledTimes(2)
    client.refresh()
    expect(signedIn).toHaveBeenCalledTimes(3)
  })

  it('does not keep trying when the backend rejects the token', async () => {
    vi.useFakeTimers()
    backend.accepts = false
    client.start()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(client.status.get().value).toBe('rejected')
    expect(backend.connections).toBe(1)
  })

  it('ignores messages it cannot read', async () => {
    client.start()
    await online()
    const listener = vi.fn()
    client.on('notes.changed', listener)
    backend.socket.onmessage?.({ data: '{broken' })
    backend.socket.onmessage?.({ data: '{"payload":{}}' })
    backend.emit('notes.changed', { id: 1 })
    expect(listener).toHaveBeenCalledOnce()
  })
})
