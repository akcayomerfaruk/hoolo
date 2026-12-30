import { useEffect, useState } from 'react'

import { t } from '../../i18n'
import { recordingStore, stopRecording } from './recording'

const clock = (seconds: number) => {
  const [hours, minutes, rest] = [
    Math.floor(seconds / 3600),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
  ]
  return `${hours ? `${hours}:` : ''}${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
}

/** In the title bar, so it is seen on every page: nobody may be recorded without a sign. */
export function RecordingBar() {
  const { phase, startedAt, current } = recordingStore.useFields('phase', 'startedAt', 'current')
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    if (phase !== 'recording') return undefined
    const look = () => setSeconds(Math.floor((Date.now() - startedAt) / 1000))
    look()
    const timer = setInterval(look, 1_000)
    return () => clearInterval(timer)
  }, [phase, startedAt])

  if (phase === 'recording') {
    return (
      <div className="running-bar">
        <span role="status">{t('recording.running')}</span>
        <time>{clock(seconds)}</time>
        <button type="button" onClick={() => void stopRecording()}>
          {t('recording.finish')}
        </button>
      </div>
    )
  }
  return current && phase === 'idle' ? (
    <span className="connection" role="status">
      <span className="spinner" aria-hidden="true" />
      {t('recording.writing')}
    </span>
  ) : null
}
