import { useEffect } from 'react'

import { client } from '../../core/client'
import { t } from '../../i18n'
import { IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { controlPlayer, homeStore, loadTrack } from './store'

const LOOK_EVERY_MS = 3_000

/** Whatever plays on this computer: a song, a film or a page in the browser. Nothing is shown while nothing plays. */
export function Player({ small = false }: { small?: boolean }) {
  const track = homeStore.use((state) => state.track)
  const online = client.status.use((state) => state.value === 'online')

  useEffect(() => {
    if (!online) return undefined
    // Not while nobody can see it.
    const look = () =>
      document.documentElement.classList.contains('is-away') ||
      void loadTrack().catch(() => undefined)
    look()
    const timer = setInterval(look, LOOK_EVERY_MS)
    return () => clearInterval(timer)
  }, [online])

  if (!track) return null
  return (
    <section className={`player ${small ? 'is-small' : ''}`} aria-label={t('player.title')}>
      {track.picture ? (
        <img src={track.picture} alt="" />
      ) : (
        <span className="icon-tile">
          <Icon name="music" size={small ? 16 : 22} />
        </span>
      )}
      <div>
        <strong>{track.title}</strong>
        <span>{[track.artist, track.app].filter(Boolean).join(' · ')}</span>
      </div>
      <IconButton
        icon="previous"
        label={t('media.previous')}
        disabled={!track.can_previous}
        onClick={() => void controlPlayer('previous')}
      />
      <IconButton
        icon={track.playing ? 'pause' : 'play'}
        className="media-play"
        label={t(track.playing ? 'player.pause' : 'player.play')}
        onClick={() => void controlPlayer('play_pause')}
      />
      <IconButton
        icon="next"
        label={t('media.next')}
        disabled={!track.can_next}
        onClick={() => void controlPlayer('next')}
      />
    </section>
  )
}
