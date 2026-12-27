import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { ScreenControl } from '../../core/types'
import { t } from '../../i18n'
import { attempt } from '../../ui/feedback'
import { announce } from '../focus/store'

/** The task Hoolo is doing in another program right now. */
export const controlStore = createStore<{ control: ScreenControl | null }>({ control: null })
const { get, set } = controlStore

const isRunning = (control: ScreenControl | null) =>
  control?.state === 'working' || control?.state === 'asking'

export const stopControl = () => attempt(() => client.request('screen_control.stop'))

/** Every window shows it; only the main one makes room for it and tells how it ended. */
export const connectControl = (leads = true) => {
  const take = (control: ScreenControl | null) => {
    const before = get().control
    set({ control: isRunning(control) ? control : null })
    if (!leads || !control) return
    if (isRunning(control) && before?.id !== control.id)
      window.hooloDesktop?.windowControl('minimize')
    if (!isRunning(control))
      announce(
        control.note,
        t(control.state === 'done' ? 'control.done' : 'control.ended', {
          program: control.program,
        }),
      )
  }
  const stops = [
    client.whenOnline(
      () =>
        void client
          .request<{ control: ScreenControl | null }>('screen_control.get')
          .then(({ control }) => take(control))
          .catch(() => undefined),
    ),
    client.on('screen_control.changed', (payload) => take(payload.control as ScreenControl)),
    client.status.subscribe(() => client.status.get().value !== 'online' && set({ control: null })),
  ]
  return () => stops.forEach((stop) => stop())
}
