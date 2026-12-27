import { useState } from 'react'

import { client } from '../../core/client'
import { navigate } from '../../core/route'
import type { LiveState } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { isLive, live, liveStore } from './conversation'
import { LiveOrb } from './LiveOrb'

const LIVE_LABELS: Record<LiveState, MessageKey> = {
  IDLE: 'live.idle',
  CONNECTING: 'live.connecting',
  LISTENING: 'live.listening',
  RESPONDING: 'live.responding',
  INTERRUPTED: 'live.interrupted',
  TOOL_RUNNING: 'live.tool_running',
  RECONNECTING: 'live.reconnecting',
  PAUSED: 'live.paused',
  ERROR: 'live.error',
}

/** Only the voice, nothing else on the screen. */
export function LivePage() {
  const [text, setText] = useState('')
  const [writing, setWriting] = useState(false)
  const { state, muted, error, looking, hidden } = liveStore.use((current) => current)
  const online = client.status.use((status) => status.value === 'online')
  const running = isLive(state)

  const send = () => {
    if (live.sendText(text)) setText('')
  }

  return (
    <section className="live-page" aria-label={t('live.title')}>
      <h1 className="sr-only">{t('live.title')}</h1>
      <IconButton
        icon="down"
        label={t('live.back')}
        className="live-back"
        onClick={() => navigate('chat')}
      />
      <div className="live-stage">
        <LiveOrb
          state={state}
          size="focus"
          label={t(running ? 'live.back' : 'live.start')}
          disabled={!online}
          onClick={() => (running ? navigate('chat') : void live.start())}
        />
        <p className="live-status" role="status">
          {error ?? t(LIVE_LABELS[state])}
        </p>
        {looking ? (
          <p className="live-looking" role="status">
            <Icon name="eye" size={16} />
            {hidden.length
              ? t('live.looking_hidden', { names: hidden.join(', ') })
              : t('live.looking')}
          </p>
        ) : (
          !error && <p className="hint">{t(running ? 'live.hint_running' : 'live.hint')}</p>
        )}
        {!running && (
          <Button
            variant="primary"
            className="button-large"
            icon="wave"
            disabled={!online}
            onClick={() => void live.start()}
          >
            {t(state === 'ERROR' ? 'common.retry' : 'live.start')}
          </Button>
        )}
      </div>
      {running && (
        <div>
          {writing && (
            <form
              className="live-write"
              onSubmit={(event) => {
                event.preventDefault()
                send()
              }}
            >
              <input
                className="input"
                autoFocus
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder={t('live.write')}
                aria-label={t('live.write')}
              />
              <IconButton
                icon="send"
                label={t('chat.send')}
                type="submit"
                disabled={!text.trim()}
              />
            </form>
          )}
          <div className="live-bar">
            <button
              type="button"
              aria-pressed={!muted}
              aria-label={t(muted ? 'live.unmute' : 'live.mute')}
              onClick={() => void live.toggleMute()}
            >
              <span>
                <Icon name={muted ? 'micOff' : 'mic'} size={22} />
              </span>
              {t('live.microphone')}
            </button>
            <button
              type="button"
              aria-pressed={looking}
              aria-label={t(looking ? 'live.look_stop' : 'live.look')}
              onClick={() => live.look(!looking)}
            >
              <span>
                <Icon name="monitor" size={22} />
              </span>
              {t('live.screen')}
            </button>
            <button type="button" aria-pressed={writing} onClick={() => setWriting(!writing)}>
              <span>
                <Icon name="keyboard" size={22} />
              </span>
              {t('live.keyboard')}
            </button>
            <button
              type="button"
              className="live-end"
              aria-label={t('live.end')}
              onClick={() => {
                void live.stop()
                navigate('chat')
              }}
            >
              <span>
                <Icon name="close" size={22} />
              </span>
              {t('live.finish')}
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
