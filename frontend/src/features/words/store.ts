import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { Word } from '../../core/types'
import { t } from '../../i18n'
import { attempt, toast } from '../../ui/feedback'

export type WordFields = Pick<
  Word,
  'term' | 'language' | 'meaning' | 'part_of_speech' | 'phonetic' | 'sentence' | 'translation'
>
export type WordExport =
  { format: 'table' } | { format: 'lingua'; target: string; native: string; helpers: string[] }

export const PARTS_OF_SPEECH = [
  'noun',
  'verb',
  'adjective',
  'adverb',
  'pronoun',
  'preposition',
  'conjunction',
  'interjection',
  'article',
  'numeral',
] as const
/** The languages Lingua has notebooks for. */
export const LINGUA_LANGUAGES = ['en', 'de', 'fr', 'es', 'it', 'tr'] as const

export const wordStore = createStore<{ words: Word[]; loaded: boolean }>({
  words: [],
  loaded: false,
})
const { set } = wordStore

const load = async () =>
  set({ words: (await client.request<{ words: Word[] }>('words.list')).words, loaded: true })

export const createWord = (word: WordFields) =>
  attempt(
    async () => (await client.request<{ word: Word }>('words.create', word)).word,
    t('words.saved'),
  )

export const updateWord = (id: number, changes: Partial<WordFields>) =>
  attempt(
    async () =>
      (await client.request<{ word: Word }>('words.update', { word_id: id, ...changes })).word,
    t('words.saved'),
  )

export const reviewWord = (id: number, known: boolean) =>
  attempt(
    async () => (await client.request<{ word: Word }>('words.review', { word_id: id, known })).word,
  )

export const deleteWord = (id: number) =>
  attempt(() => client.request('words.delete', { word_id: id }))

export const exportWords = (options: WordExport) =>
  attempt(async () => {
    const { filename, content, count } = await client.request<{
      filename: string
      content: string
      count: number
    }>('words.export', options)
    const saved = await window.hooloDesktop?.saveText(filename, content)
    if (saved) toast('success', t('words.exported', { count }))
    return saved
  })

export const connectWords = () => {
  const stops = [
    client.whenOnline(() => void attempt(load)),
    client.on('words.changed', () => void attempt(load)),
  ]
  return () => stops.forEach((stop) => stop())
}
