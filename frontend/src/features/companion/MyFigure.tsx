import { settingsStore } from '../settings/store'
import { Figure } from './Figure'
import type { Mood } from './Figure'

/** Hoolo in the shape the user has chosen. */
export function MyFigure({ mood }: { mood?: Mood }) {
  const kind = settingsStore.use((state) => state.desktop?.petKind ?? 'logo')
  const picture = settingsStore.use((state) => state.desktop?.petPicture)
  return <Figure kind={kind} picture={picture} mood={mood} />
}
