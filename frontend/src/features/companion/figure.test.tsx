import { act, render } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'

import { Figure } from './Figure'

beforeEach(() => {
  vi.useFakeTimers()
})

const wait = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms)
  })

it('rests, moves for a moment and rests again', () => {
  const { container } = render(<Figure kind="cat" mood="idle" />)
  const moves = () => /figure-(blink|stretch)/.test(container.firstElementChild?.className ?? '')
  expect(moves()).toBe(false)
  wait(3_900)
  expect(moves()).toBe(false)
  wait(5_200)
  let moving = 0
  for (let step = 0; step < 600; step += 1) {
    if (moves()) moving += 1
    wait(100)
  }
  expect(moving).toBeGreaterThan(0)
  expect(moving).toBeLessThan(600 * 0.25)
})

it('stands still as a picture and needs no timer for it', () => {
  render(<Figure kind="owl" />)
  expect(vi.getTimerCount()).toBe(0)
})

it('greets when another character is chosen, and the old one leaves', () => {
  const { container, rerender } = render(<Figure kind="cat" mood="idle" />)
  const figure = container.firstElementChild!
  expect(figure.className).not.toContain('figure-arriving')
  rerender(<Figure kind="owl" mood="idle" />)
  expect(figure.className).toContain('figure-arriving figure-is-owl')
  expect(figure.querySelectorAll('svg')).toHaveLength(2)
  wait(1_800)
  expect(figure.className).not.toContain('figure-arriving')
  expect(figure.querySelectorAll('svg')).toHaveLength(1)
})

it('changes a still picture without a greeting', () => {
  const { container, rerender } = render(<Figure kind="cat" />)
  rerender(<Figure kind="owl" />)
  expect(container.querySelectorAll('svg')).toHaveLength(1)
})
