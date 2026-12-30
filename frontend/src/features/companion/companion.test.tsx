import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../App'
import { client } from '../../core/client'
import { navigate } from '../../core/route'
import { FakeBackend, fakeDesktop, providers } from '../../test/backend'
import { sayVowels } from '../../test/voice'
import { toastStore } from '../../ui/feedback'
import { toolStore } from '../approvals/store'
import { chatStore } from '../chat/store'
import { settingsStore } from '../settings/store'
import { mayAsk } from '../words/asking'
import { loadCall } from './call'
import { connectCompanion, earStore, forgetTaughtCall, teachCall } from './companion'
import { loadWindows } from '../../test/windows'

beforeAll(loadWindows)

const microphone = vi.hoisted(() => ({
  listeners: [] as Array<(samples: Float32Array, rate: number) => void>,
  opened: 0,
  fails: false,
}))

vi.mock('../live/audio', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../live/audio')>()),
  Microphone: class {
    start = async (onSound: (samples: Float32Array, rate: number) => void) => {
      if (microphone.fails) throw new Error('no microphone')
      microphone.opened += 1
      microphone.listeners = [onSound]
    }
    stop = async () => {
      microphone.listeners = []
    }
  },
}))

let backend: FakeBackend
let desktop: HooloDesktop
/** What the desktop shell would tell the page. */
const tell: {
  layout?: (layout: PetLayout) => void
  called?: (by: PetCall) => void
  live?: (state: object) => void
  locked?: (locked: boolean) => void
} = {}

const withGemini = {
  ...providers,
  credentials: {
    ...providers.credentials,
    gemini_api_key: { ...providers.credentials.gemini_api_key, configured: true },
  },
}
const withoutGemini = {
  ...providers,
  credentials: {
    ...providers.credentials,
    gemini_api_key: { ...providers.credentials.gemini_api_key, configured: false },
  },
}

const word = {
  id: 'doc-1',
  term: 'serendipity',
  sentence: 'It was pure serendipity.',
  source: 'Chrome',
}

beforeEach(() => {
  backend = new FakeBackend().install()
  backend.answers['screen.pointed'] = word
  desktop = fakeDesktop({
    onPetLayout: (listener) => {
      tell.layout = listener
      return () => undefined
    },
    onPetCalled: (listener) => {
      tell.called = listener
      return () => undefined
    },
    onLive: (listener) => {
      tell.live = listener
      return () => undefined
    },
    onLocked: (listener) => {
      tell.locked = listener
      return () => undefined
    },
    // Like the real shell, which answers with the new layout.
    openPet: vi.fn(({ open }: { open: boolean }) =>
      act(() => tell.layout?.({ open, left: true, above: true })),
    ),
  })
  window.hooloDesktop = desktop
  Object.assign(microphone, { listeners: [], opened: 0, fails: false })
})

afterEach(() => {
  client.stop()
  for (const store of [chatStore, toolStore, settingsStore, toastStore, earStore]) store.reset()
  navigate('chat')
})

describe('the corner', () => {
  const openCorner = async () => {
    navigate('pet')
    render(<App />)
    await waitFor(() => expect(client.status.get().value).toBe('online'))
    await waitFor(() => expect(settingsStore.get().desktop).not.toBeNull())
    return screen.findByRole('button', { name: /^Hoolo:/ })
  }

  it('asks about the selected text and saves the answer', async () => {
    fireEvent.click(await openCorner(), { detail: 1 })
    expect(await screen.findByText('“serendipity”')).toBeVisible()
    expect(backend.last('screen.pointed')).toMatchObject({ with_word: false })

    fireEvent.click(screen.getByRole('button', { name: 'Anlamı ne?' }))
    await waitFor(() =>
      expect(backend.last('message.user')).toMatchObject({
        content: 'Bu ne demek?',
        document_ids: ['doc-1'],
      }),
    )
    act(() => {
      backend.emit('message.assistant', { content: 'Mutlu tesadüf', session_id: 1 })
      backend.emit('agent.state_changed', { state: 'PAUSED' })
    })
    expect(await screen.findByText('Mutlu tesadüf')).toBeVisible()

    fireEvent.click(await screen.findByRole('button', { name: 'Kelimelerime kaydet' }))
    await waitFor(() =>
      expect(backend.last('message.user')).toMatchObject({ content: 'Bunu kelimelerime kaydet.' }),
    )
    act(() => backend.emit('words.changed'))
    expect(
      await screen.findByRole('button', { name: 'Hoolo: Kelime kaydedildi' }),
    ).toBeInTheDocument()
  })

  it('answers a click at once and is not closed by an impatient second one', async () => {
    const figure = await openCorner()
    const time = vi.spyOn(performance, 'now')
    fireEvent.click(figure, { detail: 1 })
    expect(figure).toHaveClass('is-called')
    fireEvent.click(figure, { detail: 1 })
    await waitFor(() => expect(figure).toHaveAttribute('aria-expanded', 'true'))
    await waitFor(() => expect(figure).not.toHaveClass('is-called'))
    expect(desktop.openPet).toHaveBeenCalledOnce()

    const opened = performance.now()
    time.mockReturnValue(opened + 1_000)
    fireEvent.click(figure, { detail: 1 })
    expect(desktop.openPet).toHaveBeenCalledOnce()
    time.mockReturnValue(opened + 2_000)
    fireEvent.click(figure, { detail: 1 })
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: false })
    time.mockRestore()
  })

  it('reads the word under the mouse for the shortcut and talks when it is pressed again', async () => {
    await openCorner()
    act(() => settingsStore.set({ providers: withGemini }))
    delete backend.answers['screen.pointed']
    act(() => tell.called?.('shortcut'))
    await waitFor(() => expect(backend.last('screen.pointed')).toMatchObject({ with_word: true }))
    // The panel comes after the reading, so it neither covers the word nor takes the selection away.
    expect(desktop.openPet).not.toHaveBeenCalled()
    act(() =>
      backend.emit('screen.pointed.result', {
        ...word,
        request_id: backend.last('screen.pointed')?.request_id,
      }),
    )
    await waitFor(() =>
      expect(desktop.openPet).toHaveBeenLastCalledWith({ open: true, focus: true }),
    )
    expect(desktop.askLive).not.toHaveBeenCalled()
    act(() => tell.called?.('shortcut'))
    expect(desktop.askLive).toHaveBeenCalledExactlyOnceWith('talk')
  })

  it('starts talking after a snap without taking the keyboard', async () => {
    await openCorner()
    act(() => settingsStore.set({ providers: withGemini }))
    act(() => tell.called?.('snap'))
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: true, focus: false })
    expect(desktop.askLive).toHaveBeenCalledExactlyOnceWith('talk')

    act(() =>
      tell.live?.({ state: 'LISTENING', muted: false, error: null, looking: true, ear: false }),
    )
    expect(screen.getByText('Hoolo ekranını görüyor')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Ekranımı gösterme' }))
    fireEvent.click(screen.getByRole('button', { name: 'Konuşmayı bitir' }))
    expect(vi.mocked(desktop.askLive).mock.calls.slice(1)).toEqual([['share'], ['stop']])
  })

  it('changes the text selected in another program', async () => {
    backend.answers['writing.selection'] = {
      id: 's1',
      text: 'Merhba dünya',
      source: 'Notepad · Mektup',
      writable: true,
    }
    backend.answers['writing.run'] = (payload) => ({
      text: payload.task === 'own' ? 'Selam dünya' : 'Merhaba dünya',
    })
    backend.answers['writing.replace'] = {}
    await openCorner()
    act(() => tell.called?.('text'))
    expect(await screen.findByText('Merhba dünya')).toBeVisible()
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: true, focus: true })

    fireEvent.click(screen.getByRole('button', { name: 'Düzelt' }))
    const result = await screen.findByRole('textbox', { name: 'Sonuç' })
    expect(result).toHaveValue('Merhaba dünya')
    // The own wish goes on with the result, which the user may also change by hand.
    fireEvent.change(result, { target: { value: 'Merhaba dünya!' } })
    const wish = screen.getByRole('textbox', { name: /Sonucu değiştir/ })
    fireEvent.change(wish, { target: { value: 'daha samimi' } })
    fireEvent.submit(wish)
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'Sonuç' })).toHaveValue('Selam dünya'),
    )
    expect(backend.last('writing.run')).toMatchObject({
      selection_id: 's1',
      task: 'own',
      instruction: 'daha samimi',
      text: 'Merhaba dünya!',
    })

    fireEvent.click(screen.getByRole('button', { name: 'Yerine yaz' }))
    // The panel gives the keyboard back first.
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: false })
    await waitFor(() =>
      expect(backend.last('writing.replace')).toMatchObject({
        selection_id: 's1',
        text: 'Selam dünya',
      }),
    )
  })

  it('asks a saved word in a small panel without taking the keyboard', async () => {
    const saved = {
      id: 7,
      term: 'owl',
      language: 'en',
      meaning: 'baykuş',
      part_of_speech: '',
      phonetic: '',
      sentence: 'An owl!',
      translation: '',
      source: '',
      stage: 0,
      due_on: '2026-01-01',
      created_at: '',
      updated_at: '',
    }
    backend.answers['words.list'] = { words: [saved] }
    backend.answers['words.review'] = { word: saved }
    localStorage.clear()
    await openCorner()
    act(() => tell.called?.('word'))
    expect(await screen.findByText('owl')).toBeVisible()
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: true, focus: false, small: true })
    expect(mayAsk(new Date())).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Anlamı göster' }))
    expect(screen.getByText('baykuş')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Bildim' }))
    await waitFor(() =>
      expect(backend.last('words.review')).toMatchObject({ word_id: 7, known: true }),
    )
    expect(desktop.openPet).toHaveBeenLastCalledWith({ open: false })
  })

  it('only offers to copy a reply, and says when nothing is selected', async () => {
    backend.answers['writing.selection'] = {
      id: 's1',
      text: 'Yarın gelir misin?',
      source: 'Chrome',
      writable: true,
    }
    backend.answers['writing.run'] = { text: 'Tabii, gelirim.' }
    await openCorner()
    act(() => tell.called?.('text'))
    fireEvent.click(await screen.findByRole('button', { name: 'Yanıt yaz' }))
    expect(await screen.findByRole('button', { name: 'Kopyala' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Yerine yaz' })).not.toBeInTheDocument()

    backend.answers['writing.selection'] = { id: null, text: '', source: '', writable: false }
    act(() => tell.called?.('text'))
    expect(await screen.findByText(/Seçili yazı bulunamadı/)).toBeVisible()
  })

  it('records one question when there is no Gemini key', async () => {
    await openCorner()
    act(() => settingsStore.set({ providers: withoutGemini }))
    act(() => tell.called?.('snap'))
    await waitFor(() => expect(chatStore.get().dictation).not.toBe('off'))
    expect(desktop.askLive).not.toHaveBeenCalled()
    act(() => backend.emit('stt.transcript', { content: 'Bu ne demek?' }))
    await waitFor(() =>
      expect(backend.last('message.user')).toMatchObject({
        content: 'Bu ne demek?',
        document_ids: ['doc-1'],
      }),
    )
  })

  it('shows a question from Hoolo by itself', async () => {
    await openCorner()
    act(() =>
      backend.emit('tool.approval.requested', {
        request_id: 'a1',
        tool_name: 'share_screen',
        summary: 'Ekranın gösterilsin mi?',
        risk: 'screen_capture',
      }),
    )
    expect(await screen.findByRole('alertdialog')).toHaveTextContent('Ekranın gösterilsin mi?')
    expect(screen.getAllByRole('alertdialog')).toHaveLength(1)
    expect(desktop.openPet).toHaveBeenCalledWith({ open: true, focus: false })
  })

  it('is dragged without being pressed', async () => {
    const figure = await openCorner()
    fireEvent.pointerDown(figure, { button: 0, screenX: 10, screenY: 10 })
    fireEvent.pointerMove(figure, { screenX: 60, screenY: 10 })
    fireEvent.pointerUp(figure)
    fireEvent.click(figure, { detail: 1 })
    expect(vi.mocked(desktop.movePet).mock.calls.flat()).toEqual(['start', 'move', 'end'])
    expect(desktop.openPet).not.toHaveBeenCalled()
  })
})

describe('waiting for a snap', () => {
  const RATE = 48_000
  const quiet = (seconds: number) =>
    Float32Array.from({ length: RATE * seconds }, (_, index) => (index % 2 ? 0.0005 : -0.0005))
  const withSnap = () => {
    const sound = quiet(1.5)
    for (let index = 0; index < RATE * 0.05; index += 1)
      sound[RATE * 0.8 + index] +=
        0.4 * Math.exp(-index / RATE / 0.006) * Math.sin((2 * Math.PI * 2_500 * index) / RATE)
    return sound
  }
  let disconnect: () => void
  const devices = new EventTarget()

  beforeEach(async () => {
    vi.stubGlobal('navigator', Object.create(navigator, { mediaDevices: { value: devices } }))
    client.start()
    await waitFor(() => expect(client.status.get().value).toBe('online'))
    settingsStore.set({
      general: { ...(await import('../../test/backend')).general, onboarding_completed: true },
      desktop: await desktop.getPreferences(),
    })
    disconnect = connectCompanion()
  })
  afterEach(() => {
    disconnect()
    vi.unstubAllGlobals()
  })

  const choose = async (changes: Partial<DesktopPreferences>) => {
    settingsStore.set({ desktop: { ...(await desktop.getPreferences()), ...changes } })
    await new Promise((resolve) => setTimeout(resolve))
  }

  it('never opens the microphone unless the user turned it on', async () => {
    await choose({ snap: 'off' })
    expect(microphone.opened).toBe(0)
    expect(desktop.allowPet).toHaveBeenLastCalledWith(true)
  })

  it('calls the corner, and closes the microphone while something else listens or the screen is locked', async () => {
    await choose({ snap: 'single' })
    expect(earStore.get().open).toBe(true)
    microphone.listeners[0](withSnap(), RATE)
    expect(desktop.callPet).toHaveBeenCalledOnce()

    chatStore.set({ dictation: 'listening' })
    await waitFor(() => expect(microphone.listeners).toHaveLength(0))
    chatStore.set({ dictation: 'off' })
    await waitFor(() => expect(microphone.listeners).toHaveLength(1))
    tell.locked?.(true)
    await waitFor(() => expect(earStore.get().open).toBe(false))
    tell.locked?.(false)
    await waitFor(() => expect(earStore.get().open).toBe(true))
    await choose({ snap: 'off' })
    await waitFor(() => expect(microphone.listeners).toHaveLength(0))
  })

  it('only counts while it is tried out in the settings', async () => {
    await choose({ snap: 'single' })
    earStore.set({ testing: true })
    microphone.listeners[0](withSnap(), RATE)
    expect(earStore.get()).toMatchObject({ snaps: 1, cracks: 1 })
    expect(desktop.callPet).not.toHaveBeenCalled()
  })

  it('learns the user’s call and then answers to it', async () => {
    const say = (...vowels: Parameters<typeof sayVowels>[0]) =>
      microphone.listeners[0](sayVowels(vowels, { rate: RATE }), RATE)
    await choose({ callEnabled: true })
    expect(earStore.get().open).toBe(false)
    act(teachCall)
    await waitFor(() => expect(microphone.listeners).toHaveLength(1))
    say('e', 'i', 'u', 'o')
    say('o', 'a')
    expect(earStore.get()).toMatchObject({ odd: true })
    say('e', 'i', 'u', 'o')
    say('e', 'i', 'u', 'o')
    expect(earStore.get().teaching).toHaveLength(2)
    say('e', 'i', 'u', 'o')
    expect(earStore.get()).toMatchObject({ teaching: null, odd: false })
    expect(loadCall()).toHaveLength(3)
    expect(desktop.callPet).not.toHaveBeenCalled()

    await waitFor(() => expect(microphone.listeners).toHaveLength(1))
    say('o', 'a')
    expect(desktop.callPet).not.toHaveBeenCalled()
    say('e', 'i', 'u', 'o')
    expect(desktop.callPet).toHaveBeenCalledOnce()
    act(forgetTaughtCall)
    await waitFor(() => expect(microphone.listeners).toHaveLength(0))
    expect(loadCall()).toEqual([])
  })

  it('says so when there is no microphone, and starts when one is plugged in', async () => {
    microphone.fails = true
    await choose({ snap: 'double' })
    await waitFor(() => expect(earStore.get()).toMatchObject({ open: false, failed: true }))
    microphone.fails = false
    devices.dispatchEvent(new Event('devicechange'))
    await waitFor(() => expect(earStore.get()).toMatchObject({ open: true, failed: false }))
  })
})
