import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'

import { App } from '../../App'
import { client } from '../../core/client'
import { navigate } from '../../core/route'
import { FakeBackend, fakeDesktop } from '../../test/backend'
import { toastStore } from '../../ui/feedback'
import { controlStore } from './store'
import { loadWindows } from '../../test/windows'

beforeAll(loadWindows)

const control = {
  id: 'c1',
  goal: 'Bir daire çiz',
  program: 'mspaint',
  state: 'working',
  step: 1,
  note: 'Fırçayı seçiyorum',
}

let backend: FakeBackend
let desktop: HooloDesktop

beforeEach(() => {
  backend = new FakeBackend().install()
  desktop = fakeDesktop()
  window.hooloDesktop = desktop
})

afterEach(() => {
  client.stop()
  for (const store of [controlStore, toastStore]) store.reset()
  delete window.hooloDesktop
  navigate('home')
})

describe('Hoolo using the screen', () => {
  it('makes room, shows that it is working, can be stopped, and tells how it ended', async () => {
    render(<App />)
    await screen.findByRole('navigation')
    act(() => backend.emit('screen_control.changed', { control }))
    expect(desktop.windowControl).toHaveBeenCalledWith('minimize')
    expect(desktop.publishLive).toHaveBeenLastCalledWith(
      expect.objectContaining({ controlling: true }),
    )
    act(() => backend.emit('screen_control.changed', { control: { ...control, step: 2 } }))
    expect(desktop.windowControl).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: 'Durdur' }))
    await waitFor(() => expect(backend.last('screen_control.stop')).toBeDefined())
    act(() =>
      backend.emit('screen_control.changed', {
        control: { ...control, state: 'stopped', note: 'Durdurdun.' },
      }),
    )
    expect(screen.queryByRole('button', { name: 'Durdur' })).not.toBeInTheDocument()
    expect(desktop.notify).toHaveBeenLastCalledWith('mspaint: iş yarım kaldı', 'Durdurdun.')
    expect(desktop.publishLive).toHaveBeenLastCalledWith(
      expect.objectContaining({ controlling: false }),
    )
  })

  it('is only turned on after the risks were shown', async () => {
    navigate('settings/privacy')
    render(<App />)
    const toggle = await screen.findByRole('switch', { name: 'Programları senin yerine kullanmak' })
    expect(toggle).not.toBeChecked()
    fireEvent.click(toggle)
    const dialog = await screen.findByRole('alertdialog')
    expect(backend.last('settings.general.update')).toBeUndefined()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aç' }))
    await waitFor(() =>
      expect(backend.last('settings.general.update')).toMatchObject({
        screen_control_enabled: true,
      }),
    )
  })
})
