import { HooloError } from '../core/client'
import { createStore } from '../core/store'
import { t } from '../i18n'

type ToastKind = 'success' | 'info' | 'error'
type Toast = {
  id: number
  kind: ToastKind
  message: string
  action?: { label: string; run: () => void }
}

export const toastStore = createStore<{ toasts: Toast[] }>({ toasts: [] })
const DURATION_MS: Record<ToastKind, number> = { success: 4_000, info: 6_000, error: 9_000 }
const MAX_VISIBLE = 4
let nextId = 1

export const dismissToast = (id: number) =>
  toastStore.set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }))

export const toast = (
  kind: ToastKind,
  message: string,
  action?: Toast['action'],
  durationMs = DURATION_MS[kind],
) => {
  // The same message twice only restarts its time.
  const others = toastStore.get().toasts.filter((item) => item.message !== message)
  const id = nextId++
  toastStore.set({ toasts: [...others, { id, kind, message, action }].slice(-MAX_VISIBLE) })
  setTimeout(() => dismissToast(id), durationMs)
  return id
}

/** What went wrong, in words the user can act on. */
export const errorText = (error: unknown): string => {
  if (error instanceof HooloError) {
    if (error.message === 'offline') return t('error.offline')
    if (error.message === 'timeout') return t('error.timeout')
    if (error.message) return error.message
  }
  return t('error.unknown')
}

export const showError = (error: unknown) => toast('error', errorText(error))

/** Run an action from a button; a failure becomes a message instead of a silent error. */
export const attempt = async <T>(
  action: () => Promise<T>,
  success?: string,
): Promise<T | undefined> => {
  try {
    const result = await action()
    if (success) toast('success', success)
    return result
  } catch (error) {
    showError(error)
    return undefined
  }
}
