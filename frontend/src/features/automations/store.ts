import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { Automation, AutomationDraft, AutomationRun } from '../../core/types'
import { t } from '../../i18n'
import { attempt, toast } from '../../ui/feedback'
import { announce } from '../focus/store'

type AutomationState = {
  automations: Automation[]
  runs: AutomationRun[]
  running: string[]
  loaded: boolean
}

export const automationStore = createStore<AutomationState>({
  automations: [],
  runs: [],
  running: [],
  loaded: false,
})
const { set } = automationStore

const load = async () => {
  const { automations, runs } = await client.request<{
    automations: Automation[]
    runs: AutomationRun[]
  }>('automations.list')
  set({ automations, runs, loaded: true })
}

const reload = () => void attempt(load)

/** Throws with the reason, so that the editor can show it and stay open. */
export const saveAutomation = async (automation: AutomationDraft, id?: string) => {
  await client.request('automations.save', { automation, ...(id ? { automation_id: id } : {}) })
  await load()
}

export const toggleAutomation = (id: string, enabled: boolean) =>
  attempt(async () => {
    await client.request('automations.toggle', { automation_id: id, enabled })
    await load()
  })

export const deleteAutomation = (id: string) =>
  attempt(async () => {
    await client.request('automations.delete', { automation_id: id })
    await load()
  }, t('automations.deleted'))

export const runAutomation = (id: string) =>
  attempt(() => client.request('automations.run', { automation_id: id }))
export const cancelAutomation = (id: string) =>
  attempt(() => client.request('automations.cancel', { automation_id: id }))

export const connectAutomations = () => {
  const stops = [
    client.whenOnline(reload),
    client.on('automations.changed', reload),
    client.on('automation.started', (payload) =>
      set((state) => ({ running: [...state.running, String(payload.automation_id)] })),
    ),
    client.on(
      ['automation.completed', 'automation.failed', 'automation.cancelled'],
      (payload, type) => {
        set((state) => ({ running: state.running.filter((id) => id !== payload.automation_id) }))
        const title = String(payload.title ?? '')
        if (type === 'automation.failed') toast('error', t('automations.failed', { title }))
        else if (type === 'automation.completed') {
          const results = (payload.results ?? []) as AutomationRun['results']
          const failed = results.filter((result) => !result.ok)
          if (failed.length) toast('error', `${title}: ${failed[0].message}`)
          else toast('success', t('automations.completed', { title }))
        }
        reload()
      },
    ),
    client.on('automation.notification', (payload) => announce(String(payload.message ?? ''))),
    client.on('automation.missed', (payload) => {
      toast('info', String(payload.message ?? ''))
      reload()
    }),
    client.on('automation.rejected', (payload) => toast('error', String(payload.message ?? ''))),
  ]
  return () => stops.forEach((stop) => stop())
}
