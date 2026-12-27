import type { Note } from '../../core/types'
import { daysFromToday } from '../../i18n'
import type { MessageKey } from '../../i18n'

const noon = (day: string) => `${day}T12:00:00`

type Group = { id: string; title: MessageKey; notes: Note[] }

/** What is late comes first, what has no day comes last. */
export const groupTodos = (notes: Note[]): Group[] => {
  const byDay = [...notes].sort((a, b) => (a.due_on ?? '').localeCompare(b.due_on ?? ''))
  const when = (note: Note) => (note.due_on ? Math.sign(daysFromToday(noon(note.due_on))) : null)
  const groups: Group[] = [
    { id: 'late', title: 'notes.late', notes: byDay.filter((note) => when(note) === -1) },
    { id: 'today', title: 'date.today', notes: byDay.filter((note) => when(note) === 0) },
    { id: 'coming', title: 'notes.coming', notes: byDay.filter((note) => when(note) === 1) },
    { id: 'someday', title: 'notes.someday', notes: byDay.filter((note) => when(note) === null) },
  ]
  return groups.filter((group) => group.notes.length > 0)
}
