import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../App'
import { client } from '../../core/client'
import { navigate } from '../../core/route'
import type { Focus, Track, Word } from '../../core/types'
import { FakeBackend, fakeDesktop } from '../../test/backend'
import { toastStore } from '../../ui/feedback'
import { focusStore } from '../focus/store'
import { mayAsk, noteAsked } from '../words/asking'
import { dueWords } from '../words/review'
import { skyIcon } from './sky'
import { homeStore } from './store'
import { loadWindows } from '../../test/windows'

beforeAll(loadWindows)

const IDLE: Focus = {
  phase: 'idle',
  goal: '',
  minutes: 25,
  break_minutes: 5,
  round: 0,
  rounds: 1,
  started_at: null,
  ends_at: null,
}
const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()
const running = (changes: Partial<Focus> = {}): Focus => ({
  ...IDLE,
  phase: 'focus',
  round: 1,
  ends_at: inMinutes(25),
  ...changes,
})

const word = (id: number, changes: Partial<Word> = {}): Word => ({
  id,
  term: `word${id}`,
  language: 'en',
  meaning: `anlam${id}`,
  part_of_speech: '',
  phonetic: '',
  sentence: '',
  translation: '',
  source: '',
  stage: 0,
  due_on: '2026-01-01',
  created_at: '2026-01-01 08:00:00',
  updated_at: '2026-01-01 08:00:00',
  ...changes,
})

const track: Track = {
  key: 'a',
  title: 'Yağmur',
  artist: 'Biri',
  app: 'Spotify',
  playing: true,
  can_next: true,
  can_previous: false,
  picture: null,
}

let backend: FakeBackend
let desktop: HooloDesktop

const start = async () => {
  render(<App />)
  await screen.findByRole('navigation')
}

beforeEach(() => {
  localStorage.clear()
  backend = new FakeBackend().install()
  desktop = fakeDesktop()
  window.hooloDesktop = desktop
  navigate('home')
})

afterEach(() => {
  client.stop()
  homeStore.reset()
  focusStore.reset()
  toastStore.reset()
  delete window.hooloDesktop
})

describe('home', () => {
  it('shows the weather, what is to do and what is coming', async () => {
    backend.answers['home.weather'] = {
      place: 'Ankara',
      weather: {
        temperature: 12,
        feels_like: 10,
        sky: 'parçalı bulutlu',
        code: 116,
        days: [{ date: '2026-01-01', low: 3, high: 14, rain: 80, code: 296 }],
      },
    }
    backend.answers['notes.list'] = {
      notes: [
        {
          id: 1,
          kind: 'todo',
          title: 'Fatura',
          content: '',
          due_on: '2026-01-01',
          done: false,
          pinned: false,
          created_at: '',
          updated_at: '2026-01-01',
        },
        {
          id: 2,
          kind: 'todo',
          title: 'Uzak iş',
          content: '',
          due_on: '2999-01-01',
          done: false,
          pinned: false,
          created_at: '',
          updated_at: '2026-01-01',
        },
      ],
    }
    await start()
    expect(await screen.findByText('12°')).toBeInTheDocument()
    expect(screen.getByText('%80')).toBeInTheDocument()
    const todo = await screen.findByRole('checkbox', { name: 'Fatura' })
    expect(screen.queryByText('Uzak iş')).not.toBeInTheDocument()
    fireEvent.click(todo)
    await waitFor(() =>
      expect(backend.last('notes.update')).toMatchObject({ note_id: 1, done: true }),
    )
  })

  it('asks for the city while none is chosen and takes a question to the chat', async () => {
    await start()
    expect(await screen.findByRole('button', { name: 'Şehrini seç' })).toBeInTheDocument()
    const field = screen.getByRole('textbox', { name: 'Hoolo’ya sor…' })
    fireEvent.change(field, { target: { value: 'Merhaba' } })
    fireEvent.submit(field)
    await waitFor(() => expect(window.location.hash).toBe('#chat'))
  })

  it('shows and controls what is playing, and asks for the cover only once', async () => {
    backend.answers['media.playing'] = { track }
    backend.answers['media.control'] = { ok: true }
    await start()
    const player = await screen.findByRole('region', { name: 'Şu an çalan' })
    expect(within(player).getByText('Biri · Spotify')).toBeInTheDocument()
    expect(within(player).getByRole('button', { name: 'Önceki parça' })).toBeDisabled()
    fireEvent.click(within(player).getByRole('button', { name: 'Duraklat' }))
    expect(await within(player).findByRole('button', { name: 'Çal' })).toBeInTheDocument()
    await waitFor(() =>
      expect(backend.last('media.control')).toMatchObject({ action: 'play_pause' }),
    )
    await waitFor(() => expect(backend.last('media.playing')).toMatchObject({ known: 'a' }), {
      timeout: 2_000,
    })
  })

  it('knows the kinds of weather', () => {
    expect([
      skyIcon(113),
      skyIcon(113, true),
      skyIcon(116),
      skyIcon(248),
      skyIcon(389),
      skyIcon(338),
      skyIcon(296),
      skyIcon(null),
    ]).toEqual(['sun', 'moon', 'partly', 'fog', 'storm', 'snow', 'rain', 'cloud'])
  })
})

describe('focus', () => {
  it('keeps messages back until the break and lets alarms through', async () => {
    backend.answers['focus.start'] = { focus: running({ goal: 'Rapor' }) }
    await start()
    fireEvent.change(
      await screen.findByRole('textbox', { name: 'Ne üzerinde çalışacaksın? (isteğe bağlı)' }),
      { target: { value: 'Rapor' } },
    )
    fireEvent.click(screen.getByRole('button', { name: 'Başlat' }))
    expect(await screen.findByRole('timer')).toHaveTextContent(/2[45]:\d\d/)
    expect(backend.last('focus.start')).toMatchObject({
      minutes: 25,
      break_minutes: 5,
      rounds: 1,
      goal: 'Rapor',
    })

    vi.mocked(desktop.notify).mockClear()
    act(() => backend.emit('automation.notification', { message: 'Su iç' }))
    act(() => backend.emit('automation.notification', { message: 'Kalk' }))
    expect(desktop.notify).not.toHaveBeenCalled()
    expect(screen.getByText('2 bildirim bekliyor')).toBeInTheDocument()

    act(() =>
      backend.emit('focus.changed', {
        change: 'break',
        focus: running({ phase: 'break', ends_at: inMinutes(5) }),
      }),
    )
    const said = vi.mocked(desktop.notify).mock.calls.map(([, message]) => message)
    expect(said).toEqual([
      'Mola zamanı! 5 dakika dinlen.',
      'Sen odaktayken 2 bildirim geldi:\n• Su iç\n• Kalk',
    ])
  })
})

describe('asking words', () => {
  it('goes through the words that are due and repeats the forgotten one', async () => {
    backend.answers['words.list'] = {
      words: [
        word(1),
        word(2, { due_on: '2026-01-02' }),
        word(3, { due_on: '2999-01-01' }),
        word(4, { meaning: '' }),
        word(5, { due_on: null }),
      ],
    }
    backend.answers['words.review'] = { word: word(1) }
    await start()
    fireEvent.click(await screen.findByRole('button', { name: 'Başla' }))
    expect(await screen.findByText('word1')).toBeInTheDocument()
    expect(screen.queryByText('anlam1')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Anlamı göster' }))
    fireEvent.click(screen.getByRole('button', { name: 'Bilemedim' }))
    await waitFor(() =>
      expect(backend.last('words.review')).toMatchObject({ word_id: 1, known: false }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Anlamı göster' }))
    fireEvent.click(screen.getByRole('button', { name: 'Bildim' }))
    await waitFor(() =>
      expect(backend.last('words.review')).toMatchObject({ word_id: 2, known: true }),
    )
    expect(screen.getByText('word1')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Anlamı göster' }))
    fireEvent.click(screen.getByRole('button', { name: 'Bildim' }))
    expect(await screen.findByText(/2 kelimeden 1 tanesini bildin/)).toBeInTheDocument()
    expect(backend.sent.filter((message) => message.type === 'words.review')).toHaveLength(2)
  })

  it('asks rarely and only by day', () => {
    const at = (hour: number, day = 5) => new Date(2026, 0, day, hour)
    expect([mayAsk(at(8)), mayAsk(at(9)), mayAsk(at(22))]).toEqual([false, true, false])
    noteAsked(at(9).getTime())
    expect([mayAsk(at(11)), mayAsk(at(12))]).toEqual([false, true])
    noteAsked(at(12).getTime())
    noteAsked(at(15).getTime())
    expect([mayAsk(at(21)), mayAsk(at(9, 6))]).toEqual([false, true])
    expect(
      dueWords(
        [word(1, { stage: 2 }), word(2, { due_on: '2025-01-01' }), word(3)],
        '2026-01-01',
      ).map((item) => item.id),
    ).toEqual([2, 3, 1])
  })
})
