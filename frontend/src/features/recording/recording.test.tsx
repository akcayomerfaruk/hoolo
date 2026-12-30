import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../App'
import { client } from '../../core/client'
import { navigate } from '../../core/route'
import type { Recording } from '../../core/types'
import { FakeBackend, fakeDesktop } from '../../test/backend'
import { toastStore } from '../../ui/feedback'
import { noteStore } from '../notes/store'
import { recordingStore } from './recording'
import { loadWindows } from '../../test/windows'

beforeAll(loadWindows)

const running: Recording = {
  id: 'r1',
  note_id: 5,
  title: 'Toplantı',
  state: 'recording',
  seconds: 0,
  problem: '',
}
const note = {
  id: 5,
  kind: 'note',
  title: 'Bütçe',
  content: '- Onaylandı',
  due_on: null,
  done: false,
  pinned: false,
  created_at: '',
  updated_at: '2026-01-01',
}

class Track extends EventTarget {
  stopped = false
  stop = () => {
    this.stopped = true
  }
}
const stream = (track: Track, picture?: Track) => ({
  getTracks: () => [track, ...(picture ? [picture] : [])],
  getAudioTracks: () => [track],
  getVideoTracks: () => (picture ? [picture] : []),
})

type Processor = { onaudioprocess: ((event: unknown) => void) | null; connect: () => void }
let processor: Processor
class FakeContext {
  state = 'running'
  destination = {}
  createScriptProcessor = () => {
    processor = { onaudioprocess: null, connect: () => undefined }
    return processor
  }
  createMediaStreamSource = () => ({ connect: () => undefined })
  createGain = () => ({ gain: { value: 1 }, connect: () => undefined })
  close = async () => {
    this.state = 'closed'
  }
}

let backend: FakeBackend
let desktop: HooloDesktop
let microphone: Track
let computer: Track
let picture: Track
const asked = { microphone: vi.fn(), computer: vi.fn() }

const hear = (seconds: number) =>
  processor.onaudioprocess?.({
    inputBuffer: { getChannelData: () => new Float32Array(16_000 * seconds).fill(0.1) },
  })

beforeEach(async () => {
  ;[microphone, computer, picture] = [new Track(), new Track(), new Track()]
  asked.microphone.mockReset().mockResolvedValue(stream(microphone))
  asked.computer.mockReset().mockResolvedValue(stream(computer, picture))
  vi.stubGlobal(
    'navigator',
    Object.create(navigator, {
      mediaDevices: {
        value: Object.assign(new EventTarget(), {
          getUserMedia: asked.microphone,
          getDisplayMedia: asked.computer,
        }),
      },
    }),
  )
  vi.stubGlobal('AudioContext', FakeContext)
  backend = new FakeBackend().install()
  backend.answers['notes.list'] = { notes: [note] }
  backend.answers['recording.start'] = { recording: running }
  backend.answers['recording.sound'] = { recording: { ...running, seconds: 4 } }
  backend.answers['recording.stop'] = { recording: { ...running, state: 'finishing' } }
  backend.answers['notes.create'] = { note }
  desktop = fakeDesktop()
  window.hooloDesktop = desktop
  navigate('notes')
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Toplantı veya ders notu' }))
})

afterEach(() => {
  client.stop()
  for (const store of [recordingStore, noteStore, toastStore]) store.reset()
  delete window.hooloDesktop
  vi.unstubAllGlobals()
})

const begin = async () => {
  fireEvent.click(screen.getByRole('checkbox', { name: 'Kaydedilen herkesin haberi ve izni var.' }))
  fireEvent.click(screen.getByRole('button', { name: 'Kaydı başlat' }))
  await waitFor(() => expect(recordingStore.get().phase).toBe('recording'))
}

describe('writing a meeting down', () => {
  it('needs the consent of everyone, shows a sign, and ends with the chosen tasks', async () => {
    expect(screen.getByRole('button', { name: 'Kaydı başlat' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Mikrofon ve bilgisayarın sesi' }))
    await begin()
    // Only the sound of the computer is used, the picture is dropped at once.
    expect(picture.stopped).toBe(true)
    expect(computer.stopped).toBe(false)
    const bar = document.querySelector<HTMLElement>('.titlebar') ?? document.body
    expect(within(bar).getByText('Kayıt sürüyor')).toBeInTheDocument()
    expect(desktop.publishLive).toHaveBeenLastCalledWith(
      expect.objectContaining({ recording: true }),
    )

    act(() => hear(3))
    expect(backend.last('recording.sound')).toBeUndefined()
    act(() => hear(2))
    await waitFor(() =>
      expect(String(backend.last('recording.sound')?.sound)).toHaveLength(
        Math.ceil((5 * 32_000) / 3) * 4,
      ),
    )

    fireEvent.click(within(bar).getByRole('button', { name: 'Bitir' }))
    await waitFor(() =>
      expect(backend.last('recording.stop')).toMatchObject({ recording_id: 'r1' }),
    )
    expect([microphone.stopped, computer.stopped]).toEqual([true, true])
    expect(within(bar).getByText('Notun yazılıyor…')).toBeInTheDocument()
    expect(desktop.publishLive).toHaveBeenLastCalledWith(
      expect.objectContaining({ recording: false }),
    )

    act(() =>
      backend.emit('recording.done', {
        recording: { ...running, state: 'done', title: 'Bütçe' },
        tasks: ['Raporu gönder', 'Salonu ayır'],
      }),
    )
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Salonu ayır' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ekle ve notu aç' }))
    expect(await screen.findByRole('textbox', { name: 'Başlık' })).toHaveValue('Bütçe')
    expect(
      backend.sent
        .filter((message) => message.type === 'notes.create')
        .map((message) => message.payload.title),
    ).toEqual(['Raporu gönder'])
  })

  it('ends the recording when the microphone is gone, and says so when there is none', async () => {
    await begin()
    expect(asked.computer).not.toHaveBeenCalled()
    act(() => void microphone.dispatchEvent(new Event('ended')))
    await waitFor(() => expect(backend.last('recording.stop')).toBeDefined())
    act(() =>
      backend.emit('recording.done', {
        recording: { ...running, state: 'done', problem: 'Özet çıkarılamadı' },
        tasks: [],
      }),
    )
    expect(await screen.findByText('Özet çıkarılamadı')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Notu aç' }))

    asked.microphone.mockRejectedValue(new DOMException('no', 'NotFoundError'))
    backend.sent.length = 0
    fireEvent.click(await screen.findByRole('button', { name: 'Bitti' }))
    fireEvent.click(screen.getByRole('button', { name: 'Toplantı veya ders notu' }))
    fireEvent.click(
      screen.getByRole('checkbox', { name: 'Kaydedilen herkesin haberi ve izni var.' }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Kaydı başlat' }))
    await waitFor(() => expect(backend.last('recording.stop')).toBeDefined())
    expect(recordingStore.get().phase).toBe('idle')
    expect(toastStore.get().toasts.at(-1)?.message).toMatch(/[Mm]ikrofon/)
  })
})
