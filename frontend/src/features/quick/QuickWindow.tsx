import { useEffect, useRef, useState } from 'react'

import { client } from '../../core/client'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Markdown } from '../chat/Markdown'
import { chatStore, sendMessage } from '../chat/store'
import { Thinking } from '../chat/Thinking'
import { MyFigure } from '../companion/MyFigure'

const IDEAS: Array<[IconName, MessageKey]> = [
  ['sun', 'quick.idea_today'],
  ['tiles', 'chat.example_windows'],
  ['bell', 'quick.idea_reminder'],
]

/** A small window over everything else: ask, read, press Escape. */
export function QuickWindow() {
  const { messages, partial, agentState } = chatStore.useFields('messages', 'partial', 'agentState')
  const online = client.status.use((state) => state.value === 'online')
  const [text, setText] = useState('')
  /** Only what happened since the window was opened is shown. */
  const [firstShown, setFirstShown] = useState(Number.POSITIVE_INFINITY)
  const input = useRef<HTMLInputElement>(null)
  const answers = messages
    .slice(firstShown)
    .filter((message) => message.sender !== 'user' && message.sender !== 'tool')

  useEffect(() => {
    input.current?.focus()
    return window.hooloDesktop?.onQuickShown(() => {
      setFirstShown(Number.POSITIVE_INFINITY)
      setText('')
      input.current?.focus()
    })
  }, [])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) =>
      event.key === 'Escape' && window.hooloDesktop?.hideQuick()
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const ask = async () => {
    const position = messages.length
    if (!(await sendMessage(text))) return
    setFirstShown(position)
    setText('')
  }

  return (
    <main className="quick">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void ask()
        }}
      >
        <MyFigure mood={agentState === 'THINKING' ? 'thinking' : 'idle'} />
        <input
          ref={input}
          value={text}
          placeholder={t(online ? 'quick.ask' : 'chat.waiting')}
          aria-label={t('quick.ask')}
          onChange={(event) => setText(event.target.value)}
        />
        <IconButton
          icon="external"
          label={t('quick.open')}
          onClick={() => window.hooloDesktop?.showMain('chat')}
        />
      </form>
      <div className="quick-answer" aria-live="polite">
        {answers.map((message) => (
          <div key={message.id} className={message.sender === 'error' ? 'field-error' : ''}>
            <Markdown content={message.text} />
          </div>
        ))}
        {agentState === 'THINKING' && (
          <>
            {partial && (
              <div aria-live="off">
                <Markdown content={partial} />
              </div>
            )}
            <Thinking />
          </>
        )}
        {answers.length > 0 && agentState !== 'THINKING' && (
          <Button variant="quiet" onClick={() => window.hooloDesktop?.showMain('chat')}>
            {t('quick.continue')}
          </Button>
        )}
        {answers.length === 0 && agentState !== 'THINKING' && (
          <div className="quick-ideas">
            {IDEAS.map(([icon, text]) => (
              <button
                type="button"
                key={text}
                onClick={() => {
                  setText(t(text))
                  input.current?.focus()
                }}
              >
                <Icon name={icon} />
                {t(text)}
              </button>
            ))}
          </div>
        )}
      </div>
      <footer>
        <kbd>Enter</kbd>
        {t('quick.send')}
        <kbd>Esc</kbd>
        {t('quick.close')}
      </footer>
    </main>
  )
}
