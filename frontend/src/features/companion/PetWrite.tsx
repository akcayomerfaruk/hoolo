import type { Ref } from 'react'

import { client } from '../../core/client'
import { t } from '../../i18n'
import { IconButton } from '../../ui/controls'
import { cancelDictation, chatStore, finishDictation } from '../chat/store'
import type { CompanionState } from './companion'
import { isTalking } from './pet'

function Dictating({ finishing }: { finishing: boolean }) {
  return (
    <div className="pet-write">
      <span className="pet-dictating" role="status">
        {t(finishing ? 'dictation.finishing' : 'dictation.listening')}
      </span>
      <IconButton icon="close" label={t('dictation.cancel')} onClick={cancelDictation} />
      <IconButton icon="send" label={t('dictation.send')} onClick={() => finishDictation(true)} />
    </div>
  )
}

/** The buttons of a spoken conversation, which itself runs in the main window. */
function LiveButtons({ live }: { live: CompanionState }) {
  return (
    <>
      <IconButton
        icon="monitor"
        active={live.looking}
        aria-pressed={live.looking}
        label={t(live.looking ? 'live.look_stop' : 'live.look')}
        onClick={() => window.hooloDesktop?.askLive('share')}
      />
      <IconButton
        icon={live.muted ? 'micOff' : 'mic'}
        active={!live.muted}
        label={t(live.muted ? 'live.unmute' : 'live.mute')}
        onClick={() => window.hooloDesktop?.askLive('mute')}
      />
      <IconButton
        icon="stop"
        className="pet-end"
        label={t('live.end')}
        onClick={() => window.hooloDesktop?.askLive('stop')}
      />
    </>
  )
}

/** Where a question is typed or spoken. */
export function PetWrite({
  text,
  live,
  input,
  onText,
  onSubmit,
  onTalk,
}: {
  text: string
  live: CompanionState
  input: Ref<HTMLInputElement>
  onText: (text: string) => void
  onSubmit: () => void
  onTalk: () => void
}) {
  const online = client.status.use((state) => state.value === 'online')
  const dictation = chatStore.use((state) => state.dictation)
  if (dictation !== 'off') return <Dictating finishing={dictation === 'finishing'} />
  return (
    <form
      className="pet-write"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
    >
      <input
        ref={input}
        value={text}
        placeholder={t(online ? 'quick.ask' : 'chat.waiting')}
        aria-label={t('quick.ask')}
        onChange={(event) => onText(event.target.value)}
      />
      {isTalking(live) ? (
        <LiveButtons live={live} />
      ) : (
        <IconButton icon="wave" label={t('pet.talk')} disabled={!online} onClick={onTalk} />
      )}
    </form>
  )
}
