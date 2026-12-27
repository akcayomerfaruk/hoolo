import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { Focus } from '../../core/types'
import { t } from '../../i18n'
import { attempt, toast } from '../../ui/feedback'

const IDLE: Focus = {
  phase: 'idle',
  goal: '',
  minutes: 25,
  break_minutes: 5,
  round: 0,
  rounds: 1,
  started_at: null,
  ends_at: null,
}

/** `held` are messages that wait until the user has finished concentrating. */
export const focusStore = createStore<{ focus: Focus; held: string[] }>({ focus: IDLE, held: [] })
const { get, set } = focusStore

const take = (payload: { focus?: unknown }) => {
  if (payload.focus) set({ focus: payload.focus as Focus })
}

export const startFocus = (minutes: number, breakMinutes: number, rounds: number, goal: string) =>
  attempt(async () =>
    take(
      await client.request('focus.start', { minutes, break_minutes: breakMinutes, rounds, goal }),
    ),
  )

export const stopFocus = () => attempt(async () => take(await client.request('focus.stop')))

/** Something Hoolo wants to say. While the user concentrates it waits; alarms and questions do not come through here. */
export const announce = (message: string, title = 'Hoolo') => {
  if (!message) return
  if (get().focus.phase === 'focus') {
    set((state) => ({ held: [...state.held, message] }))
    return
  }
  toast('info', message)
  window.hooloDesktop?.notify(title, message)
}

const release = () => {
  const { held } = get()
  if (!held.length) return
  set({ held: [] })
  announce(
    held.length === 1
      ? held[0]
      : [t('focus.held', { count: held.length }), ...held.map((message) => `• ${message}`)].join(
          '\n',
        ),
  )
}

/** Every window shows the time; only the main one speaks about it. */
export const connectFocus = (speaks = true) => {
  const stops = [
    client.whenOnline(
      () =>
        void client
          .request('focus.get')
          .then(take)
          .catch(() => undefined),
    ),
    client.on('focus.changed', (payload) => {
      take(payload)
      if (!speaks) return
      const { break_minutes: minutes, goal } = get().focus
      if (payload.change === 'break') announce(t('focus.break_now', { minutes }))
      if (payload.change === 'resumed') window.hooloDesktop?.notify('Hoolo', t('focus.resumed'))
      if (payload.change === 'finished')
        announce(goal ? t('focus.finished_goal', { goal }) : t('focus.finished'))
      if (get().focus.phase !== 'focus') release()
    }),
  ]
  return () => stops.forEach((stop) => stop())
}
