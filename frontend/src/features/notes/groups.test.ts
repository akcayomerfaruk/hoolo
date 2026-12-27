import { expect, it } from 'vitest'

import type { Note } from '../../core/types'
import { isoDay } from '../../ui/calendar'
import { groupTodos } from './groups'

const day = (days: number) => {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return isoDay(date)
}
const todo = (id: number, due_on: string | null) =>
  ({ id, due_on, kind: 'todo', title: String(id), content: '', done: false }) as Note

it('sorts to-dos into late, today, coming and without a day', () => {
  const groups = groupTodos([
    todo(1, null),
    todo(2, day(5)),
    todo(3, day(0)),
    todo(4, day(-2)),
    todo(5, day(1)),
  ])
  expect(groups.map((group) => [group.id, group.notes.map((note) => note.id)])).toEqual([
    ['late', [4]],
    ['today', [3]],
    ['coming', [5, 2]],
    ['someday', [1]],
  ])
  expect(groupTodos([])).toEqual([])
})
