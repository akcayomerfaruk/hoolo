import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { ToolApproval, ToolExecution } from '../../core/types'
import { showError } from '../../ui/feedback'

type ToolState = { approval: ToolApproval | null; execution: ToolExecution | null }

export const toolStore = createStore<ToolState>({ approval: null, execution: null })
const { get, set } = toolStore

export const respond = async (approved: boolean) => {
  const { approval } = get()
  if (!approval) return
  set({ approval: null })
  try {
    await client.request('tool.approval.respond', { approved }, { requestId: approval.request_id })
  } catch (error) {
    showError(error)
  }
}

export const cancelExecution = () => {
  const { execution } = get()
  if (execution) client.send('tool.execution.cancel', { execution_id: execution.execution_id })
}

export const connectTools = () => {
  const stops = [
    client.on('tool.approval.requested', (payload) => {
      set({ approval: payload as unknown as ToolApproval })
      window.hooloDesktop?.notify('Hoolo', String(payload.summary ?? ''))
    }),
    client.on(
      ['tool.approval.resolved', 'tool.approval.error'],
      (payload) => get().approval?.request_id === payload.request_id && set({ approval: null }),
    ),
    client.on('tool.executing', (payload) =>
      set({ execution: payload as unknown as ToolExecution }),
    ),
    client.on(
      'tool.completed',
      (payload) =>
        get().execution?.execution_id === payload.execution_id && set({ execution: null }),
    ),
    client.status.subscribe(
      () => client.status.get().value !== 'online' && set({ approval: null, execution: null }),
    ),
  ]
  return () => stops.forEach((stop) => stop())
}
