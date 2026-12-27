import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { Note } from '../../core/types'
import { attempt } from '../../ui/feedback'

export const noteStore = createStore<{ notes: Note[]; loaded: boolean }>({
  notes: [],
  loaded: false,
})
const { set } = noteStore

const load = async () =>
  set({ notes: (await client.request<{ notes: Note[] }>('notes.list')).notes, loaded: true })

export const createNote = (
  note: Pick<Note, 'kind'> & Partial<Pick<Note, 'title' | 'content' | 'due_on'>>,
) => attempt(async () => (await client.request<{ note: Note }>('notes.create', note)).note)

export const updateNote = (
  id: number,
  changes: Partial<Pick<Note, 'title' | 'content' | 'done' | 'pinned' | 'due_on'>>,
) => {
  // Shown at once; the list from the backend follows.
  set((state) => ({
    notes: state.notes.map((note) => (note.id === id ? { ...note, ...changes } : note)),
  }))
  return attempt(
    async () =>
      (await client.request<{ note: Note }>('notes.update', { note_id: id, ...changes })).note,
  )
}

export const deleteNote = (id: number) =>
  attempt(() => client.request('notes.delete', { note_id: id }))

export const connectNotes = () => {
  const stops = [
    client.whenOnline(() => void attempt(load)),
    client.on('notes.changed', () => void attempt(load)),
  ]
  return () => stops.forEach((stop) => stop())
}
