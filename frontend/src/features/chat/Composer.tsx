import { useEffect, useRef } from 'react'

import { client } from '../../core/client'
import { navigate } from '../../core/route'
import { t } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { isLive, live, liveStore } from '../live/conversation'
import { LiveOrb } from '../live/LiveOrb'
import {
  addDocuments,
  cancelDictation,
  chatStore,
  finishDictation,
  removeDocument,
  sendMessage,
  startDictation,
  stopAnswer,
  stopSpeaking,
} from './store'

const MAX_HEIGHT_PX = 200

function Dictation({ finishing }: { finishing: boolean }) {
  return (
    <div className="composer is-dictating">
      <IconButton icon="close" label={t('dictation.cancel')} onClick={cancelDictation} />
      <div className="dictation" role="status">
        <span className="dictation-wave" aria-hidden="true">
          {Array.from({ length: 24 }, (_, index) => (
            <i key={index} />
          ))}
        </span>
        {t(finishing ? 'dictation.finishing' : 'dictation.listening')}
      </div>
      <Button onClick={() => finishDictation(false)} disabled={finishing}>
        {t('dictation.to_text')}
      </Button>
      <IconButton
        icon="send"
        label={t('dictation.send')}
        className="send"
        onClick={() => finishDictation(true)}
        disabled={finishing}
      />
    </div>
  )
}

export function Composer() {
  const { draft, attachments, dictation, agentState, switching } = chatStore.useFields(
    'draft',
    'attachments',
    'dictation',
    'agentState',
    'switching',
  )
  const online = client.status.use((state) => state.value === 'online')
  const liveState = liveStore.use((state) => state.state)
  const muted = liveStore.use((state) => state.muted)
  const input = useRef<HTMLTextAreaElement>(null)
  const speaking = isLive(liveState)
  const busy = agentState === 'THINKING'

  useEffect(() => {
    const element = input.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, MAX_HEIGHT_PX)}px`
  }, [draft])

  if (dictation !== 'off') return <Dictation finishing={dictation === 'finishing'} />

  const send = async () => {
    const sent = speaking ? live.sendText(draft) : await sendMessage(draft)
    if (sent) chatStore.set({ draft: '' })
    input.current?.focus()
  }

  const chooseFile = async () => {
    const path = await window.hooloDesktop?.chooseFile('document')
    if (path) void addDocuments([path])
  }

  return (
    <div className="composer-area">
      {attachments.length > 0 && (
        <ul className="attachments" aria-label={t('chat.attachments')}>
          {attachments.map((item) => (
            <li key={item.key}>
              {item.id ? (
                <Icon name="clip" size={14} />
              ) : (
                <span className="spinner" aria-hidden="true" />
              )}
              <span>{item.name}</span>
              <IconButton
                icon="close"
                label={t('chat.remove_file', { name: item.name })}
                onClick={() => removeDocument(item)}
              />
            </li>
          ))}
        </ul>
      )}
      <div className="composer">
        {speaking && (
          <LiveOrb
            size="inline"
            state={liveState}
            label={t('live.open')}
            onClick={() => navigate('live')}
          />
        )}
        {!speaking && (
          <IconButton
            icon="clip"
            label={t('chat.attach')}
            disabled={!online}
            onClick={() => void chooseFile()}
          />
        )}
        <textarea
          ref={input}
          rows={1}
          value={draft}
          maxLength={32_000}
          onChange={(event) => chatStore.set({ draft: event.target.value })}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
            event.preventDefault()
            void send()
          }}
          placeholder={t(!online ? 'chat.waiting' : speaking ? 'live.write' : 'chat.ask')}
          aria-label={t('chat.message')}
          disabled={!online}
        />
        {agentState === 'SPEAKING' && !speaking && (
          <IconButton icon="mute" label={t('chat.stop_speaking')} onClick={stopSpeaking} />
        )}
        {speaking ? (
          <>
            <IconButton
              icon={muted ? 'micOff' : 'mic'}
              active={!muted}
              label={t(muted ? 'live.unmute' : 'live.mute')}
              onClick={() => void live.toggleMute()}
            />
            <IconButton icon="close" label={t('live.end')} onClick={() => void live.stop()} />
          </>
        ) : (
          <IconButton
            icon="mic"
            label={t('dictation.start')}
            disabled={!online || busy}
            onClick={() => startDictation()}
          />
        )}
        {busy && !speaking ? (
          <IconButton icon="stop" label={t('chat.stop')} className="send" onClick={stopAnswer} />
        ) : draft.trim() ? (
          <IconButton
            icon="send"
            label={t('chat.send')}
            className="send"
            disabled={!online || switching || attachments.some((item) => !item.id)}
            onClick={() => void send()}
          />
        ) : (
          !speaking && (
            <IconButton
              icon="wave"
              label={t('live.start')}
              className="send"
              disabled={!online}
              onClick={() => void live.start()}
            />
          )
        )}
      </div>
    </div>
  )
}
