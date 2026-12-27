import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { CalendarEvent, Track, Weather } from '../../core/types'
import { attempt, errorText } from '../../ui/feedback'
import { settingsStore } from '../settings/store'

type HomeState = {
  /** Empty while no city is chosen, null while it is being read. */
  place: string | null
  weather: Weather | null
  weatherError: string | null
  events: CalendarEvent[] | null
  eventsError: string | null
  track: Track | null
}

export const homeStore = createStore<HomeState>({
  place: null,
  weather: null,
  weatherError: null,
  events: null,
  eventsError: null,
  track: null,
})
const { get, set } = homeStore

export const loadWeather = async (again = false) => {
  try {
    const { place, weather } = await client.request<{ place: string; weather: Weather | null }>(
      'home.weather',
      { again },
    )
    set({ place, weather, weatherError: null })
  } catch (error) {
    set({ weatherError: errorText(error) })
  }
}

export const loadEvents = async () => {
  if (!settingsStore.get().providers?.credentials.google_workspace.calendar_connected) return
  try {
    set({
      events: (
        await client.request<{ events: CalendarEvent[] }>('home.events', {}, { timeoutMs: 45_000 })
      ).events,
      eventsError: null,
    })
  } catch (error) {
    set({ eventsError: errorText(error) })
  }
}

/** The cover comes only with a new track. */
export const loadTrack = async () => {
  const before = get().track
  const { track } = await client.request<{ track: Track | null }>('media.playing', {
    known: before?.key ?? '',
  })
  if (!track && !before) return
  set({
    track: track && {
      ...track,
      picture: track.picture === undefined ? before?.picture : track.picture,
    },
  })
}

export const controlPlayer = (action: 'play_pause' | 'next' | 'previous') => {
  // Shown at once; the player follows a moment later.
  if (action === 'play_pause')
    set((state) => ({ track: state.track && { ...state.track, playing: !state.track.playing } }))
  return attempt(async () => {
    await client.request('media.control', { action })
    setTimeout(() => void loadTrack().catch(() => undefined), 700)
  })
}
