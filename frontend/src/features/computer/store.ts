import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type {
  ClipboardEntry,
  ComputerStatus,
  DiskReport,
  FileOperation,
  PerformanceReport,
} from '../../core/types'
import { t } from '../../i18n'
import { attempt, dismissToast, toast } from '../../ui/feedback'

type ComputerState = {
  status: ComputerStatus | null
  apps: string[]
  clipboard: ClipboardEntry[]
  disk: DiskReport | null
  performance: PerformanceReport | null
  measuring: 'disk' | 'performance' | null
}

export const computerStore = createStore<ComputerState>({
  status: null,
  apps: [],
  clipboard: [],
  disk: null,
  performance: null,
  measuring: null,
})
const { set } = computerStore

const patchStatus = (changes: Partial<ComputerStatus>) =>
  set((state) => ({ status: state.status && { ...state.status, ...changes } }))

export const loadComputer = () =>
  attempt(async () => set({ status: await client.request<ComputerStatus>('computer.status') }))

export const loadApps = async () => {
  if (computerStore.get().apps.length) return
  set({ apps: (await client.request<{ apps: string[] }>('computer.apps.list')).apps })
}

export const setVolume = (changes: { level?: number; muted?: boolean }) =>
  attempt(async () =>
    patchStatus(await client.request<Pick<ComputerStatus, 'volume'>>('computer.volume', changes)),
  )

export const setBrightness = (level: number) =>
  attempt(async () =>
    patchStatus(
      await client.request<Pick<ComputerStatus, 'brightness'>>('computer.brightness', { level }),
    ),
  )

export const pressMedia = (action: 'play_pause' | 'next' | 'previous' | 'stop') =>
  attempt(() => client.request('computer.media', { action }))

export const runPower = (action: 'lock' | 'sleep' | 'shutdown' | 'restart' | 'cancel') =>
  attempt(async () => {
    const { message } = await client.request<{ message: string }>('computer.power', { action })
    if (action === 'cancel') toast('info', message)
  })

/** The last minute before the computer sleeps or turns off, whoever asked for it. */
export const connectPower = () => {
  let warning: number | undefined
  const forget = () => {
    if (warning !== undefined) dismissToast(warning)
    warning = undefined
  }
  const stops = [
    client.on('computer.power.pending', (payload) => {
      const message = String(payload.message ?? '')
      forget()
      warning = toast(
        'info',
        message,
        { label: t('common.cancel'), run: () => void runPower('cancel') },
        Number(payload.seconds) * 1000,
      )
      window.hooloDesktop?.notify('Hoolo', `${message} ${t('computer.power_cancel')}`)
    }),
    client.on('computer.power.cancelled', forget),
    client.on('computer.power.failed', (payload) => toast('error', String(payload.message ?? ''))),
  ]
  return () => stops.forEach((stop) => stop())
}

export const arrangeWindows = (action: 'tile' | 'minimize_all') =>
  attempt(() => client.request('computer.windows', { action }))

export const saveLayout = (name: string) =>
  attempt(async () => {
    patchStatus(
      await client.request<Pick<ComputerStatus, 'layouts'>>('computer.layouts.save', { name }),
    )
    return true
  }, t('computer.layout_saved'))

export const applyLayout = (name: string) =>
  attempt(async () => {
    const { missing } = await client.request<{ missing: string[] }>('computer.layouts.apply', {
      name,
    })
    if (missing.length) toast('info', t('computer.layout_missing', { apps: missing.join(', ') }))
  })

export const deleteLayout = (name: string) =>
  attempt(async () =>
    patchStatus(
      await client.request<Pick<ComputerStatus, 'layouts'>>('computer.layouts.delete', { name }),
    ),
  )

export const undoFiles = (operationId: number) =>
  attempt(async () => {
    const result = await client.request<{ message: string; file_operations: FileOperation[] }>(
      'computer.files.undo',
      { operation_id: operationId },
    )
    patchStatus({ file_operations: result.file_operations })
    toast('success', result.message)
  })

export const openApp = (name: string) =>
  attempt(async () => {
    const result = await client.request<{ name: string }>('computer.apps.open', { name })
    toast('success', t('computer.app_opened', { name: result.name }))
    return true
  })

export const loadClipboard = (query = '') =>
  attempt(async () => {
    const { entries, enabled } = await client.request<{
      entries: ClipboardEntry[]
      enabled: boolean
    }>('computer.clipboard.list', { query })
    set({ clipboard: entries })
    patchStatus({ clipboard_history: enabled })
  })

export const copyClipboard = (entryId: number) =>
  attempt(
    () => client.request('computer.clipboard.copy', { entry_id: entryId }),
    t('common.copied'),
  )

export const clearClipboard = () =>
  attempt(async () => {
    await client.request('computer.clipboard.clear')
    set({ clipboard: [] })
  })

export const measure = (topic: 'disk' | 'performance') =>
  attempt(async () => {
    set({ measuring: topic })
    try {
      const { report } = await client.request<{ report: unknown }>(
        'computer.health',
        { topic },
        { timeoutMs: 90_000 },
      )
      set(
        topic === 'disk'
          ? { disk: report as DiskReport }
          : { performance: report as PerformanceReport },
      )
    } finally {
      set({ measuring: null })
    }
  })
