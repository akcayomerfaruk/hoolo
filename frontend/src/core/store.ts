import { useSyncExternalStore } from 'react'

type Patch<T> = Partial<T> | ((state: T) => Partial<T>)

/** A small piece of shared state. Components re-render only when the part they select changes. */
export function createStore<T extends object>(initial: T) {
  let state = initial
  const listeners = new Set<() => void>()

  const get = () => state

  const set = (patch: Patch<T>) => {
    state = { ...state, ...(typeof patch === 'function' ? patch(state) : patch) }
    listeners.forEach((listener) => listener())
  }

  const subscribe = (listener: () => void) => {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  }

  /** The selected value must be stable: a field of the state, not a newly built object. */
  const use = <S>(selector: (state: T) => S): S =>
    useSyncExternalStore(subscribe, () => selector(state))

  return { get, set, subscribe, use, reset: () => set(initial) }
}
