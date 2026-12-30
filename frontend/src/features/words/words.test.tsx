import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'

import { App } from '../../App'
import { client } from '../../core/client'
import { navigate } from '../../core/route'
import type { Word } from '../../core/types'
import { FakeBackend, fakeDesktop } from '../../test/backend'
import { toastStore } from '../../ui/feedback'
import { settingsStore } from '../settings/store'
import { wordStore } from './store'
import { loadWindows } from '../../test/windows'

beforeAll(loadWindows)

const make = (id: number, changes: Partial<Word>): Word => ({
  id,
  term: '',
  language: 'en',
  meaning: '',
  part_of_speech: '',
  phonetic: '',
  sentence: '',
  translation: '',
  source: '',
  stage: 0,
  due_on: '2999-01-01',
  created_at: '2026-12-25 08:00:00',
  updated_at: '2026-12-25 08:00:00',
  ...changes,
})
const words = [
  make(1, {
    term: 'serendipity',
    meaning: 'mutlu tesadüf',
    part_of_speech: 'noun',
    sentence: 'It was pure serendipity.',
    source: 'Chrome',
  }),
  make(2, { term: 'Haus', meaning: 'ev', language: 'de' }),
]

let backend: FakeBackend
let desktop: HooloDesktop

beforeEach(async () => {
  backend = new FakeBackend().install()
  backend.answers['words.list'] = { words }
  desktop = fakeDesktop()
  window.hooloDesktop = desktop
  navigate('words')
  render(<App />)
  await screen.findByText('serendipity')
})

afterEach(() => {
  client.stop()
  for (const store of [wordStore, settingsStore, toastStore]) store.reset()
  navigate('chat')
})

describe('my words', () => {
  it('searches, filters and hides the meanings for practice', () => {
    fireEvent.change(screen.getByRole('searchbox', { name: 'Kelimelerde ara' }), {
      target: { value: 'TESADÜF' },
    })
    expect(screen.queryByText('Haus')).not.toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Kelimelerde ara' }), {
      target: { value: '' },
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Dil' }), { target: { value: 'de' } })
    expect(screen.queryByText('serendipity')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('switch', { name: 'Anlamları gizle' }))
    expect(screen.queryByText('ev')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Anlamı göster' }))
    expect(screen.getByText('ev')).toBeVisible()
  })

  it('edits and deletes a word', async () => {
    backend.answers['words.update'] = { word: words[0] }
    backend.answers['words.delete'] = {}
    fireEvent.click(screen.getByRole('button', { name: '“serendipity” kelimesini düzenle' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Anlam'), {
      target: { value: 'şans eseri buluş' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() =>
      expect(backend.last('words.update')).toMatchObject({
        word_id: 1,
        meaning: 'şans eseri buluş',
        term: 'serendipity',
      }),
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: '“Haus” kelimesini düzenle' }))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Sil' }))
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(backend.last('words.delete')).toMatchObject({ word_id: 2 }))
  })

  it('writes a file for the chosen Lingua notebook', async () => {
    backend.answers['words.export'] = {
      filename: 'kelimelerim-lingua-en.csv',
      content: 'csv',
      count: 1,
    }
    fireEvent.click(screen.getByRole('button', { name: 'Dışa aktar' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'Almanca' }))
    fireEvent.click(within(dialog).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() =>
      expect(desktop.saveText).toHaveBeenCalledWith('kelimelerim-lingua-en.csv', 'csv'),
    )
    expect(backend.last('words.export')).toMatchObject({
      format: 'lingua',
      target: 'en',
      native: 'tr',
      helpers: ['de'],
    })
  })

  it('shows a word saved elsewhere at once', async () => {
    backend.answers['words.list'] = { words: [make(3, { term: 'ephemeral' }), ...words] }
    act(() => backend.emit('words.changed'))
    expect(await screen.findByText('ephemeral')).toBeVisible()
  })
})
