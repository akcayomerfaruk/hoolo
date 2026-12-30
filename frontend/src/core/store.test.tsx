import { act, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'

import { createStore } from './store'

it('renders again only when a field in use changes', () => {
  const store = createStore({ draft: '', name: 'Ada', age: 1 })
  const rendered = vi.fn()
  function Person() {
    const { name, age } = store.useFields('name', 'age')
    rendered()
    return (
      <p>
        {name} {age}
      </p>
    )
  }
  render(<Person />)

  act(() => store.set({ draft: 'a' }))
  expect(rendered).toHaveBeenCalledTimes(1)
  act(() => store.set({ age: 2 }))
  expect(rendered).toHaveBeenCalledTimes(2)
  expect(screen.getByText('Ada 2')).toBeInTheDocument()
})

it('stays silent when nothing changed', () => {
  const store = createStore({ name: 'Ada' })
  const listener = vi.fn()
  store.subscribe(listener)
  store.set({ name: 'Ada' })
  expect(listener).not.toHaveBeenCalled()
})
