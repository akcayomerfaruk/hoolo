import { useRef, useSyncExternalStore } from 'react'

type Patch<T> = Partial<T> | ((state: T) => Partial<T>)

/** A small piece of shared state. Components re-render only when the part they select changes. */
export function createStore<T extends object>(initial: T) {
  let state = initial
  const listeners = new Set<() => void>()

  const get = () => state

  const set = (patch: Patch<T>) => {
    const changes = typeof patch === 'function' ? patch(state) : patch
    if ((Object.keys(changes) as Array<keyof T>).every((key) => changes[key] === state[key])) return
    state = { ...state, ...changes }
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

  /** Several fields at once. Other fields may change without a new render. */
  const useFields = <K extends keyof T>(...keys: K[]): Pick<T, K> => {
    const last = useRef<T>(state)
    return useSyncExternalStore(subscribe, () => {
      if (keys.some((key) => last.current[key] !== state[key])) last.current = state
      return last.current
    })
  }

  return { get, set, subscribe, use, useFields, reset: () => set(initial) }
}
