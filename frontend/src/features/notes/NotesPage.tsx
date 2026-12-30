import { useEffect, useMemo, useRef, useState } from 'react'

import { fold } from '../../core/fold'
import { navigate, routeStore } from '../../core/route'
import type { Note } from '../../core/types'
import { t } from '../../i18n'
import { Button, IconButton, SearchInput, Segmented } from '../../ui/controls'
import { isoDay } from '../../ui/calendar'
import { DateInput } from '../../ui/dates'
import { ConfirmDialog, Dialog } from '../../ui/Dialog'
import { Disclosure, EmptyState, Loading, Page } from '../../ui/layout'
import { recordingStore } from '../recording/recording'
import { NewRecording } from '../recording/RecordingDialogs'
import { groupTodos } from './groups'
import { createNote, deleteNote, noteStore, updateNote } from './store'

const SAVE_DELAY_MS = 600

function TodoItem({ note, onDelete }: { note: Note; onDelete: () => void }) {
  return (
    <li className={note.done ? 'is-done' : ''}>
      <label>
        <input
          type="checkbox"
          checked={note.done}
          onChange={(event) => void updateNote(note.id, { done: event.target.checked })}
        />
        <span>{note.title || note.content}</span>
      </label>
      {note.due_on && !note.done && (
        <span className="todo-day">
          <DateInput
            value={note.due_on}
            label={t('notes.due')}
            clearable
            onChange={(day) => void updateNote(note.id, { due_on: day || null })}
          />
        </span>
      )}
      <IconButton
        icon="trash"
        label={t('notes.delete_named', { title: note.title })}
        onClick={onDelete}
      />
    </li>
  )
}

function Todos({ notes, onDelete }: { notes: Note[]; onDelete: (note: Note) => void }) {
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const done = notes.filter((note) => note.done)

  const add = async () => {
    const created = await createNote({ kind: 'todo', title: title.trim(), due_on: due || null })
    if (created) {
      setTitle('')
      setDue('')
    }
  }

  return (
    <>
      <form
        className="todo-add"
        onSubmit={(event) => {
          event.preventDefault()
          void add()
        }}
      >
        <input
          value={title}
          maxLength={200}
          placeholder={t('notes.new_todo')}
          aria-label={t('notes.new_todo')}
          autoComplete="off"
          onChange={(event) => setTitle(event.target.value)}
        />
        <DateInput
          value={due}
          min={isoDay(new Date())}
          label={t('notes.due')}
          placeholder={t('notes.add_day')}
          clearable
          onChange={setDue}
        />
        <Button variant="primary" type="submit" icon="plus" disabled={!title.trim()}>
          {t('common.add')}
        </Button>
      </form>
      {notes.length === 0 && (
        <EmptyState icon="check" title={t('notes.no_todos')}>
          {t('notes.no_todos_text')}
        </EmptyState>
      )}
      {groupTodos(notes.filter((note) => !note.done)).map((group) => (
        <section key={group.id} className={`todo-group is-${group.id}`} aria-label={t(group.title)}>
          <h2>
            {t(group.title)}
            <span>{group.notes.length}</span>
          </h2>
          <ul className="todo-list">
            {group.notes.map((note) => (
              <TodoItem key={note.id} note={note} onDelete={() => onDelete(note)} />
            ))}
          </ul>
        </section>
      ))}
      {done.length > 0 && (
        <Disclosure title={t('notes.done')} note={String(done.length)}>
          <ul className="todo-list">
            {done.map((note) => (
              <TodoItem key={note.id} note={note} onDelete={() => onDelete(note)} />
            ))}
          </ul>
        </Disclosure>
      )}
    </>
  )
}

function NoteEditor({
  note,
  onClose,
  onDelete,
}: {
  note: Note
  onClose: () => void
  onDelete: () => void
}) {
  const [title, setTitle] = useState(note.title)
  const [content, setContent] = useState(note.content)
  const latest = useRef({ title, content })
  const saved = useRef({ title, content })
  latest.current = { title, content }

  const save = () => {
    const { title: newTitle, content: newContent } = latest.current
    if (newTitle === saved.current.title && newContent === saved.current.content) return
    // The backend refuses a note without any text.
    if (!newTitle.trim() && !newContent.trim()) return
    saved.current = latest.current
    void updateNote(note.id, latest.current)
  }
  const saveRef = useRef(save)
  saveRef.current = save

  useEffect(() => {
    const timer = setTimeout(() => saveRef.current(), SAVE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [title, content])
  useEffect(() => () => saveRef.current(), [])

  // A running recording goes on writing in the note. What the user has just typed is kept.
  useEffect(() => {
    if (
      latest.current.title !== saved.current.title ||
      latest.current.content !== saved.current.content
    )
      return
    saved.current = { title: note.title, content: note.content }
    setTitle(note.title)
    setContent(note.content)
  }, [note.title, note.content])

  return (
    <Dialog
      title={t('notes.edit')}
      onClose={onClose}
      footer={
        <>
          <Button className="is-left" variant="quiet" icon="trash" onClick={onDelete}>
            {t('common.delete')}
          </Button>
          <Button variant="primary" onClick={onClose}>
            {t('common.done')}
          </Button>
        </>
      }
    >
      <input
        className="note-title"
        value={title}
        maxLength={200}
        placeholder={t('notes.title')}
        aria-label={t('notes.title')}
        autoComplete="off"
        onChange={(event) => setTitle(event.target.value)}
        data-autofocus
      />
      <textarea
        className="note-text"
        value={content}
        maxLength={200_000}
        placeholder={t('notes.content')}
        aria-label={t('notes.content')}
        onChange={(event) => setContent(event.target.value)}
      />
    </Dialog>
  )
}

export function NotesPage() {
  const { notes, loaded } = noteStore.useFields('notes', 'loaded')
  const asked = Number(routeStore.use((route) => route.section)) || null
  const [recording, setRecording] = useState(false)
  const busy = recordingStore.use((state) => state.phase !== 'idle' || state.current !== null)
  const [tab, setTab] = useState<Note['kind']>(asked ? 'note' : 'todo')
  const [query, setQuery] = useState('')
  const [editingId, setEditingId] = useState<number | null>(null)
  const [deleting, setDeleting] = useState<Note | null>(null)

  // Another page asked for this note.
  useEffect(() => {
    if (!asked) return
    setTab('note')
    setEditingId(asked)
    navigate('notes')
  }, [asked])

  const wanted = fold(query.trim())
  const texts = useMemo(() => notes.map((note) => fold(`${note.title} ${note.content}`)), [notes])
  const visible = notes.filter((note, at) => note.kind === tab && texts[at].includes(wanted))
  const sorted = [...visible].sort((a, b) => Number(b.pinned) - Number(a.pinned))
  const editing = notes.find((note) => note.id === editingId)

  const addNote = async () => {
    const note = await createNote({ kind: 'note', title: t('notes.untitled') })
    if (note) setEditingId(note.id)
  }

  return (
    <Page
      title={t('nav.notes')}
      description={t('notes.description')}
      actions={
        <>
          <Button icon="mic" disabled={busy} onClick={() => setRecording(true)}>
            {t('recording.button')}
          </Button>
          {tab === 'note' && (
            <Button variant="primary" icon="plus" onClick={() => void addNote()}>
              {t('notes.new')}
            </Button>
          )}
        </>
      }
    >
      <div className="toolbar">
        <Segmented
          value={tab}
          label={t('nav.notes')}
          onChange={setTab}
          options={[
            { value: 'todo', label: t('notes.todos') },
            { value: 'note', label: t('notes.notes') },
          ]}
        />
        <SearchInput value={query} onChange={setQuery} label={t('notes.search')} />
      </div>
      {!loaded ? (
        <Loading label={t('common.loading')} />
      ) : tab === 'todo' ? (
        <Todos notes={visible} onDelete={setDeleting} />
      ) : sorted.length === 0 ? (
        <EmptyState
          icon="note"
          title={t(query ? 'notes.none_found' : 'notes.no_notes')}
          action={
            !query && (
              <Button variant="primary" icon="plus" onClick={() => void addNote()}>
                {t('notes.new')}
              </Button>
            )
          }
        >
          {!query && t('notes.no_notes_text')}
        </EmptyState>
      ) : (
        <div className="note-grid">
          {sorted.map((note) => (
            <article key={note.id} className="note">
              <button type="button" className="note-open" onClick={() => setEditingId(note.id)}>
                <strong>{note.title || t('notes.untitled')}</strong>
                <span>{note.content}</span>
              </button>
              <IconButton
                icon="pin"
                active={note.pinned}
                aria-pressed={note.pinned}
                label={t(note.pinned ? 'notes.unpin' : 'notes.pin')}
                onClick={() => void updateNote(note.id, { pinned: !note.pinned })}
              />
            </article>
          ))}
        </div>
      )}
      {editing && (
        <NoteEditor
          key={editing.id}
          note={editing}
          onClose={() => setEditingId(null)}
          onDelete={() => setDeleting(editing)}
        />
      )}
      {recording && <NewRecording onClose={() => setRecording(false)} />}
      {deleting && (
        <ConfirmDialog
          title={t('notes.delete_question')}
          confirm={t('common.delete')}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            setEditingId(null)
            void deleteNote(deleting.id)
            setDeleting(null)
          }}
        >
          <p>{deleting.title || deleting.content.slice(0, 120)}</p>
        </ConfirmDialog>
      )}
    </Page>
  )
}
