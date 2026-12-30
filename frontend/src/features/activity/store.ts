import { client, HooloError } from '../../core/client'
import type { Payload } from '../../core/client'
import { createStore } from '../../core/store'
import type { ClockAlarm, ScheduledJob } from '../../core/types'
import { t } from '../../i18n'
import { attempt, errorText } from '../../ui/feedback'
import { announce } from '../focus/store'

type ActivityState = {
  jobs: ScheduledJob[]
  ringing: ScheduledJob | null
  alarms: ClockAlarm[] | null
  alarmsError: string | null
  alarmsLoading: boolean
}

export const activityStore = createStore<ActivityState>({
  jobs: [],
  ringing: null,
  alarms: null,
  alarmsError: null,
  alarmsLoading: false,
})
const { get, set } = activityStore

const upsert = (items: ScheduledJob[], item: ScheduledJob) =>
  items.some((existing) => existing.id === item.id)
    ? items.map((existing) => (existing.id === item.id ? { ...existing, ...item } : existing))
    : [item, ...items]

const byTime = (jobs: ScheduledJob[]) =>
  jobs
    .filter((job) => job.status === 'scheduled' || job.status === 'running')
    .sort((a, b) => a.run_at_utc.localeCompare(b.run_at_utc))

const loadActivity = async () => {
  const { jobs } = await client.request<{ jobs: ScheduledJob[] }>('jobs.list')
  set({ jobs: byTime(jobs) })
}

/** Reading the Windows Clock opens it for a moment, so this happens only on request. */
export const loadClockAlarms = async () => {
  set({ alarmsLoading: true, alarmsError: null })
  try {
    const { alarms } = await client.request<{ alarms: ClockAlarm[] }>(
      'clock_alarms.list',
      {},
      { timeoutMs: 45_000 },
    )
    set({ alarms })
  } catch (error) {
    set({ alarmsError: error instanceof HooloError ? errorText(error) : t('error.unknown') })
  } finally {
    set({ alarmsLoading: false })
  }
}

export const createReminder = (title: string, at: Date) =>
  attempt(async () => {
    await client.request('jobs.create', {
      kind: 'notification',
      title,
      job_payload: { message: title },
      run_at_utc: at.toISOString(),
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    })
    return true
  }, t('activity.reminder_created'))

export const cancelJob = (jobId: string) =>
  attempt(() => client.request('jobs.cancel', { job_id: jobId }))

export const answerAlarm = (action: 'dismiss' | 'snooze', snoozeMinutes: number) => {
  const job = get().ringing
  if (!job) return Promise.resolve(undefined)
  return attempt(async () => {
    await client.request('alarm.respond', { job_id: job.id, action, snooze_minutes: snoozeMinutes })
    set({ ringing: null })
  })
}

const remind = (payload: Payload) => announce(String(payload.message ?? ''), t('activity.reminder'))

export const connectActivity = () => {
  const stops = [
    client.whenOnline(() => void attempt(loadActivity)),
    client.on(
      ['job.created', 'job.updated', 'job.triggered', 'job.completed', 'job.failed'],
      (payload) => {
        const job = payload.job as ScheduledJob | undefined
        if (job) set((state) => ({ jobs: byTime(upsert(state.jobs, job)) }))
      },
    ),
    client.on(['job.notification', 'reminder.due'], remind),
    client.on('alarm.ringing', (payload) => {
      const job = payload.job as ScheduledJob
      set({ ringing: job })
      window.hooloDesktop?.showMain()
      window.hooloDesktop?.notify(t('activity.alarm'), job.title)
    }),
    client.on('alarm.stopped', (payload) =>
      set((state) => ({ ringing: state.ringing?.id === payload.job_id ? null : state.ringing })),
    ),
  ]
  return () => stops.forEach((stop) => stop())
}
