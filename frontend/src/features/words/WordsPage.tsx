import { memo, useMemo, useState } from 'react'

import { fold } from '../../core/fold'
import { navigate, routeStore } from '../../core/route'
import type { Word } from '../../core/types'
import { formatDay, languageName, t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import {
  Button,
  Field,
  IconButton,
  SearchInput,
  Segmented,
  Select,
  Switch,
  TextInput,
} from '../../ui/controls'
import { ConfirmDialog, Dialog } from '../../ui/Dialog'
import { EmptyState, Loading, Page, Row } from '../../ui/layout'
import { dueWords } from './review'
import { ReviewPage } from './ReviewPage'
import {
  createWord,
  deleteWord,
  exportWords,
  LINGUA_LANGUAGES,
  PARTS_OF_SPEECH,
  updateWord,
  wordStore,
} from './store'
import type { WordFields } from './store'

const EMPTY: WordFields = {
  term: '',
  language: 'en',
  meaning: '',
  part_of_speech: '',
  phonetic: '',
  sentence: '',
  translation: '',
}
const MAX_HELPERS = 3

function WordDialog({
  word,
  onClose,
  onDelete,
}: {
  word: Word | null
  onClose: () => void
  onDelete: () => void
}) {
  const [draft, setDraft] = useState<WordFields>(word ?? EMPTY)
  const change = (changes: Partial<WordFields>) =>
    setDraft((current) => ({ ...current, ...changes }))
  const languages = [...new Set([...LINGUA_LANGUAGES, draft.language].filter(Boolean))]

  const save = async () => {
    const { term, language, meaning, part_of_speech, phonetic, sentence, translation } = draft
    const fields = {
      term: term.trim(),
      language,
      meaning,
      part_of_speech,
      phonetic,
      sentence,
      translation,
    }
    if (await (word ? updateWord(word.id, fields) : createWord(fields))) onClose()
  }

  return (
    <Dialog
      title={t(word ? 'words.edit' : 'words.new')}
      onClose={onClose}
      footer={
        <>
          {word && (
            <Button className="is-left" variant="quiet" icon="trash" onClick={onDelete}>
              {t('common.delete')}
            </Button>
          )}
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" disabled={!draft.term.trim()} onClick={() => void save()}>
            {t('common.save')}
          </Button>
        </>
      }
    >
      <div className="field-pair">
        <Field label={t('words.term')}>
          {(id) => (
            <TextInput
              id={id}
              value={draft.term}
              maxLength={120}
              onChange={(event) => change({ term: event.target.value })}
              data-autofocus
            />
          )}
        </Field>
        <Field label={t('words.language')}>
          {(id) => (
            <Select
              id={id}
              value={draft.language}
              onChange={(event) => change({ language: event.target.value })}
            >
              <option value="">{t('words.unknown')}</option>
              {languages.map((code) => (
                <option value={code} key={code}>
                  {languageName(code)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <Field label={t('words.meaning')}>
        {(id) => (
          <TextInput
            id={id}
            value={draft.meaning}
            maxLength={1_000}
            onChange={(event) => change({ meaning: event.target.value })}
          />
        )}
      </Field>
      <div className="field-pair">
        <Field label={t('words.type')}>
          {(id) => (
            <Select
              id={id}
              value={draft.part_of_speech}
              onChange={(event) => change({ part_of_speech: event.target.value })}
            >
              <option value="">{t('words.unknown')}</option>
              {PARTS_OF_SPEECH.map((part) => (
                <option value={part} key={part}>
                  {t(`speech.${part}` as MessageKey)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t('words.phonetic')}>
          {(id) => (
            <TextInput
              id={id}
              value={draft.phonetic}
              maxLength={120}
              onChange={(event) => change({ phonetic: event.target.value })}
            />
          )}
        </Field>
      </div>
      <Field label={t('words.sentence')}>
        {(id) => (
          <textarea
            id={id}
            className="input"
            rows={2}
            value={draft.sentence}
            maxLength={1_000}
            onChange={(event) => change({ sentence: event.target.value })}
          />
        )}
      </Field>
      <Field label={t('words.translation')}>
        {(id) => (
          <textarea
            id={id}
            className="input"
            rows={2}
            value={draft.translation}
            maxLength={1_000}
            onChange={(event) => change({ translation: event.target.value })}
          />
        )}
      </Field>
    </Dialog>
  )
}

function ExportDialog({ onClose }: { onClose: () => void }) {
  const [format, setFormat] = useState<'lingua' | 'table'>('lingua')
  const [target, setTarget] = useState('en')
  const [native, setNative] = useState('tr')
  const [helpers, setHelpers] = useState<string[]>([])
  const others = LINGUA_LANGUAGES.filter((code) => code !== target && code !== native)
  const chosen = helpers.filter((code) => code !== target && code !== native)
  const options = LINGUA_LANGUAGES.map((code) => (
    <option value={code} key={code}>
      {languageName(code)}
    </option>
  ))

  const save = async () => {
    if (
      await exportWords(
        format === 'table' ? { format } : { format, target, native, helpers: chosen },
      )
    )
      onClose()
  }

  return (
    <Dialog
      title={t('words.export')}
      size="small"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            disabled={format === 'lingua' && target === native}
            onClick={() => void save()}
          >
            {t('common.save')}
          </Button>
        </>
      }
    >
      <Segmented
        value={format}
        label={t('words.export')}
        onChange={setFormat}
        options={[
          { value: 'lingua', label: 'Lingua' },
          { value: 'table', label: t('words.table') },
        ]}
      />
      <p className="hint export-hint">
        {t(format === 'lingua' ? 'words.lingua_text' : 'words.table_text')}
      </p>
      {format === 'lingua' && (
        <>
          <Row title={t('words.target')}>
            <Select
              value={target}
              aria-label={t('words.target')}
              onChange={(event) => setTarget(event.target.value)}
            >
              {options}
            </Select>
          </Row>
          <Row title={t('words.native')}>
            <Select
              value={native}
              aria-label={t('words.native')}
              onChange={(event) => setNative(event.target.value)}
            >
              {options}
            </Select>
          </Row>
          <div className="helper-languages" role="group" aria-label={t('words.helpers')}>
            <strong>{t('words.helpers')}</strong>
            {others.map((code) => (
              <label key={code}>
                <input
                  type="checkbox"
                  checked={chosen.includes(code)}
                  disabled={!chosen.includes(code) && chosen.length >= MAX_HELPERS}
                  onChange={(event) =>
                    setHelpers(
                      event.target.checked
                        ? [...chosen, code]
                        : chosen.filter((item) => item !== code),
                    )
                  }
                />
                {languageName(code)}
              </label>
            ))}
          </div>
        </>
      )}
    </Dialog>
  )
}

const WordCard = memo(function WordCard({
  word,
  covered,
  onOpen,
}: {
  word: Word
  covered: boolean
  onOpen: (word: Word) => void
}) {
  const [shown, setShown] = useState(false)
  const isHidden = covered && !shown
  return (
    <li className="word">
      <header>
        <div>
          <strong lang={word.language || undefined}>{word.term}</strong>
          <p className="word-about">
            {[
              word.phonetic,
              word.part_of_speech && t(`speech.${word.part_of_speech}` as MessageKey),
              word.language && languageName(word.language),
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
        </div>
        <IconButton
          icon="edit"
          label={t('words.edit_named', { term: word.term })}
          onClick={() => onOpen(word)}
        />
      </header>
      {isHidden ? (
        <button type="button" className="word-cover" onClick={() => setShown(true)}>
          {t('words.show_meaning')}
        </button>
      ) : (
        <>
          {word.meaning && <p className="word-meaning">{word.meaning}</p>}
          {word.sentence && (
            <blockquote>
              <span lang={word.language || undefined}>{word.sentence}</span>
              {word.translation && <p>{word.translation}</p>}
            </blockquote>
          )}
        </>
      )}
      <footer>
        {[formatDay(word.created_at), word.source, word.due_on === null && t('review.learned')]
          .filter(Boolean)
          .join(' · ')}
      </footer>
    </li>
  )
})

export function WordsPage() {
  const isReview = routeStore.use((route) => route.section === 'review')
  return isReview ? <ReviewPage /> : <WordList />
}

function WordList() {
  const { words, loaded } = wordStore.useFields('words', 'loaded')
  const [query, setQuery] = useState('')
  const [language, setLanguage] = useState('')
  const [covered, setCovered] = useState(false)
  const [editing, setEditing] = useState<Word | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Word | null>(null)
  const [exporting, setExporting] = useState(false)

  const languages = [...new Set(words.map((word) => word.language))].filter(Boolean).sort()
  const due = dueWords(words).length
  const wanted = fold(query.trim())
  const texts = useMemo(
    () => words.map((word) => fold(`${word.term} ${word.meaning} ${word.sentence}`)),
    [words],
  )
  const visible = words.filter(
    (word, at) => (!language || word.language === language) && texts[at].includes(wanted),
  )

  return (
    <Page
      title={t('words.title')}
      description={t('words.description')}
      actions={
        <div className="button-row">
          {due > 0 && (
            <Button icon="refresh" onClick={() => navigate('words/review')}>
              {t('review.button', { count: due })}
            </Button>
          )}
          {words.length > 0 && (
            <Button icon="download" onClick={() => setExporting(true)}>
              {t('words.export')}
            </Button>
          )}
          <Button variant="primary" icon="plus" onClick={() => setEditing('new')}>
            {t('words.new')}
          </Button>
        </div>
      }
    >
      {!loaded ? (
        <Loading label={t('common.loading')} />
      ) : words.length === 0 ? (
        <EmptyState icon="book" title={t('words.empty')}>
          {t('words.empty_text')}
        </EmptyState>
      ) : (
        <>
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} label={t('words.search')} />
            <div className="control-line">
              {languages.length > 1 && (
                <Select
                  value={language}
                  aria-label={t('words.language')}
                  onChange={(event) => setLanguage(event.target.value)}
                >
                  <option value="">{t('words.all_languages')}</option>
                  {languages.map((code) => (
                    <option value={code} key={code}>
                      {languageName(code)}
                    </option>
                  ))}
                </Select>
              )}
              <span aria-hidden="true">{t('words.cover')}</span>
              <Switch checked={covered} label={t('words.cover')} onChange={setCovered} />
            </div>
          </div>
          {visible.length === 0 && <EmptyState icon="search" title={t('words.none_found')} />}
          <ul className="word-list">
            {visible.map((word) => (
              <WordCard
                key={`${word.id}-${covered}`}
                word={word}
                covered={covered}
                onOpen={setEditing}
              />
            ))}
          </ul>
        </>
      )}
      {editing && (
        <WordDialog
          word={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onDelete={() => editing !== 'new' && setDeleting(editing)}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={t('words.delete_question')}
          confirm={t('common.delete')}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            setEditing(null)
            void deleteWord(deleting.id)
            setDeleting(null)
          }}
        >
          <p>{deleting.term}</p>
        </ConfirmDialog>
      )}
      {exporting && <ExportDialog onClose={() => setExporting(false)} />}
    </Page>
  )
}
