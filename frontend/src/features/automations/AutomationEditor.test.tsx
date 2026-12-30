import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { client } from '../../core/client'
import { FakeBackend } from '../../test/backend'
import { AutomationEditor } from './AutomationEditor'

let backend: FakeBackend

beforeEach(() => {
  backend = new FakeBackend().install()
  backend.answers['automations.save'] = {}
  client.start()
})
afterEach(() => client.stop())

it('changes the trigger and the steps, their order included, and saves them', async () => {
  const onClose = vi.fn()
  render(
    <AutomationEditor
      id="a1"
      onClose={onClose}
      initial={{
        title: 'Sabah',
        trigger: { kind: 'schedule', time: '08:00', days: [0] },
        steps: [
          { kind: 'say', text: 'Günaydın' },
          { kind: 'briefing', items: ['weather'] },
        ],
        enabled: true,
      }}
    />,
  )
  await waitFor(() => expect(client.status.get().value).toBe('online'))
  fireEvent.click(screen.getByRole('button', { name: 'Hafta içi' }))
  const steps = () => screen.getAllByRole('listitem')
  fireEvent.change(within(steps()[0]).getByRole('textbox'), { target: { value: 'Selam' } })
  fireEvent.click(within(steps()[0]).getByRole('button', { name: 'Aşağı taşı' }))
  expect(within(steps()[1]).getByRole('textbox')).toHaveValue('Selam')
  fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
  await waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(backend.last('automations.save')).toMatchObject({
    automation_id: 'a1',
    automation: {
      title: 'Sabah',
      trigger: { kind: 'schedule', time: '08:00', days: [0, 1, 2, 3, 4] },
      steps: [
        { kind: 'briefing', items: ['weather'] },
        { kind: 'say', text: 'Selam' },
      ],
    },
  })
})
