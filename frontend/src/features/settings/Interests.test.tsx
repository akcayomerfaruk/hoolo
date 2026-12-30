import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it } from 'vitest'

import { client } from '../../core/client'
import { FakeBackend } from '../../test/backend'
import { Interests } from './Interests'

let backend: FakeBackend

beforeEach(() => {
  backend = new FakeBackend().install()
  backend.answers['interests.get'] = {
    interests: { topics: ['technology'], words: [], excluded: ['spor'] },
  }
  // What was excluded before gives way to a topic that is chosen now.
  backend.answers['interests.update'] = (payload) => ({
    interests: { topics: payload.topics, words: payload.words, excluded: [] },
  })
  client.start()
})
afterEach(() => client.stop())

it('saves every choice at once and shows what the backend made of it', async () => {
  render(<Interests />)
  const sports = await screen.findByRole('button', { name: 'Spor' })
  expect(screen.getByRole('button', { name: 'Teknoloji' })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByText('spor')).toBeVisible()
  act(() => sports.click())
  await waitFor(() =>
    expect(backend.last('interests.update')).toMatchObject({
      topics: ['technology', 'sports'],
      words: [],
      excluded: ['spor'],
    }),
  )
  await waitFor(() => expect(screen.queryByText('spor')).not.toBeInTheDocument())
  expect(sports).toHaveAttribute('aria-pressed', 'true')

  const words = screen.getByRole('textbox', { name: 'Önce gelsin' })
  fireEvent.change(words, { target: { value: 'satranç' } })
  fireEvent.keyDown(words, { key: 'Enter' })
  await waitFor(() => expect(backend.last('interests.update')?.words).toEqual(['satranç']))
})
