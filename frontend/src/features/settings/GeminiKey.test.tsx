import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'

import { t } from '../../i18n'
import { GeminiKey } from './GeminiKey'

vi.mock('./store', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./store')>()),
  testCredential: () => Promise.reject(new Error()),
}))

it('keeps the button in sight each time the key is refused', async () => {
  const scroll = vi.spyOn(Element.prototype, 'scrollIntoView')
  render(<GeminiKey />)
  fireEvent.change(screen.getByLabelText(t('ai.step_paste')), { target: { value: 'wrong' } })
  const button = screen.getByRole('button', { name: t('ai.key_save') })
  for (const times of [1, 2]) {
    fireEvent.click(button)
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(times))
    expect(screen.getByRole('alert')).toBeTruthy()
    expect((scroll.mock.contexts[times - 1] as Element).contains(button)).toBe(true)
    expect(scroll).toHaveBeenLastCalledWith({ block: 'nearest' })
  }
})
