import type { ButtonHTMLAttributes } from 'react'

import { t } from '../../i18n'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { controlStore } from '../control/store'
import { settingsStore } from '../settings/store'
import type { CompanionState } from './companion'
import { Figure } from './Figure'
import type { Mood } from './Figure'

/** The small sign on the figure: what Hoolo can see, hear or press right now. */
function Mark({ live }: { live: CompanionState }) {
  const controlling = controlStore.use((state) => state.control !== null)
  const icon: IconName | null = controlling
    ? 'hand'
    : live.recording
      ? null
      : live.looking
        ? 'eye'
        : live.ear
          ? 'mic'
          : null
  if (!icon) return live.recording ? <span className="pet-mark is-recording" /> : null
  return (
    <span className={icon === 'mic' ? 'pet-mark' : 'pet-mark is-looking'}>
      <Icon name={icon} size={13} />
    </span>
  )
}

export function PetFigure({
  open,
  called,
  mood,
  status,
  live,
  focus,
  ...pressing
}: {
  open: boolean
  called: boolean
  mood: Mood
  status: string
  live: CompanionState
  /** The minutes that are left, while a focus session runs. */
  focus: { minutes: number; isBreak: boolean } | null
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  const desktop = settingsStore.use((state) => state.desktop)
  return (
    <button
      type="button"
      className={`pet-figure ${called ? 'is-called' : ''}`}
      aria-label={`Hoolo: ${status}`}
      aria-expanded={open}
      title={open ? undefined : t('pet.tip')}
      onContextMenu={(event) => {
        event.preventDefault()
        window.hooloDesktop?.showPetMenu()
      }}
      {...pressing}
    >
      <Figure kind={desktop?.petKind ?? 'logo'} picture={desktop?.petPicture} mood={mood} />
      <Mark live={live} />
      {focus && (
        <span className={`pet-focus ${focus.isBreak ? 'is-break' : ''}`} aria-hidden="true">
          {focus.minutes}
        </span>
      )}
    </button>
  )
}
