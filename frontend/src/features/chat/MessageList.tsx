import {
  memo,
  useCallback,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'

import { navigate } from '../../core/route'
import { formatTime, t, toolName } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Loading } from '../../ui/layout'
import { attempt } from '../../ui/feedback'
import { MyFigure } from '../companion/MyFigure'
import { settingsStore } from '../settings/store'
import { greeting } from './greeting'
import { Markdown } from './Markdown'
import { Thinking } from './Thinking'
import { chatStore } from './store'
import type { ChatMessage } from './store'

const NEAR_BOTTOM_PX = 120
const SETUP_CODES = new Set([
  'not_configured',
  'authentication_failed',
  'model_not_found',
  'service_unavailable',
])
const SUGGESTIONS: Array<{ icon: IconName; title: MessageKey; text: MessageKey }> = [
  { icon: 'sun', title: 'chat.idea_morning', text: 'chat.example_automation' },
  { icon: 'folder', title: 'chat.idea_tidy', text: 'chat.example_files' },
  { icon: 'tiles', title: 'chat.idea_windows', text: 'chat.example_windows' },
  { icon: 'search', title: 'chat.idea_research', text: 'chat.example_research' },
]

/** Puts the example into the message field, ready to be changed. */
const suggest = (text: string) => {
  chatStore.set({ draft: text })
  document.querySelector<HTMLTextAreaElement>('.composer textarea')?.focus()
}

const Message = memo(function Message({ message }: { message: ChatMessage }) {
  if (message.sender === 'tool') {
    return (
      <details className="tool-result">
        <summary>
          <Icon name="bolt" size={14} />
          {t('chat.tool_used', {
            name: message.detail?.split(', ').map(toolName).join(', ') || t('chat.tool'),
          })}
        </summary>
        <pre>{message.text}</pre>
      </details>
    )
  }
  if (message.sender === 'error') {
    return (
      <div className="message-error" role="alert">
        <Icon name="warning" />
        <p>{message.text}</p>
        {SETUP_CODES.has(message.detail ?? '') && (
          <Button onClick={() => navigate('settings/ai')}>{t('chat.open_ai_settings')}</Button>
        )}
      </div>
    )
  }
  return (
    <article
      className={`message message-${message.sender} ${message.written ? 'message-written' : ''}`}
      aria-label={message.sender === 'user' ? t('chat.you') : 'Hoolo'}
    >
      {message.sender === 'hoolo' && <MyFigure />}
      <div className="message-bubble">
        <Markdown content={message.text} />
        {message.interrupted && <span className="message-note">{t('chat.interrupted')}</span>}
      </div>
      <footer>
        <time>{formatTime(message.at)}</time>
        <IconButton
          icon="copy"
          label={t('chat.copy_message')}
          onClick={() =>
            void attempt(() => navigator.clipboard.writeText(message.text), t('common.copied'))
          }
        />
      </footer>
    </article>
  )
})

/** The answer while it is written. Only this part is drawn again with every new word. */
function PartialAnswer({ onGrow }: { onGrow: () => void }) {
  const { partial, agentState } = chatStore.useFields('partial', 'agentState')
  const viewingActive = chatStore.use(
    (state) => state.temporary || state.selectedId === state.activeId,
  )
  // On a slow computer typing and scrolling go first.
  const text = useDeferredValue(partial)
  useLayoutEffect(() => onGrow(), [text, onGrow])
  if (agentState !== 'THINKING') return null
  return (
    <>
      {partial && viewingActive && (
        // Read out once when it is complete, not with every word.
        <article className="message message-hoolo" aria-label="Hoolo" aria-live="off">
          <MyFigure />
          <div className="message-bubble">
            <Markdown content={text} />
          </div>
        </article>
      )}
      <Thinking />
    </>
  )
}

function Welcome() {
  const temporary = chatStore.use((state) => state.temporary)
  const ready = settingsStore.use(
    (state) => state.providers?.groups.llm.find((option) => option.selected)?.status === 'ready',
  )
  const loaded = settingsStore.use((state) => state.providers !== null)

  if (temporary) {
    return (
      <div className="welcome">
        <span className="icon-tile">
          <Icon name="incognito" size={30} />
        </span>
        <h2>{t('chat.temporary')}</h2>
        <p>{t('chat.temporary_text')}</p>
      </div>
    )
  }
  return (
    <div className="welcome">
      <MyFigure mood={loaded && !ready ? 'idle' : 'happy'} />
      <span>{t(greeting())}</span>
      <h2>{t('chat.welcome')}</h2>
      {loaded && !ready ? (
        <>
          <p>{t('chat.setup_text')}</p>
          <Button
            variant="primary"
            className="button-large"
            icon="sparkle"
            onClick={() => navigate('settings/ai')}
          >
            {t('chat.open_ai_settings')}
          </Button>
        </>
      ) : (
        <div className="suggestions">
          {SUGGESTIONS.map(({ icon, title, text }) => (
            <button type="button" key={title} onClick={() => suggest(t(text))}>
              <span className="icon-tile">
                <Icon name={icon} size={20} />
              </span>
              <span>
                <strong>{t(title)}</strong>
                <small>{t(text)}</small>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export function MessageList() {
  const { messages, loading, agentState, selectedId } = chatStore.useFields(
    'messages',
    'loading',
    'agentState',
    'selectedId',
  )
  const list = useRef<HTMLDivElement>(null)
  const following = useRef(true)
  const [behind, setBehind] = useState(false)

  const jump = (behavior: ScrollBehavior) => {
    list.current?.scrollTo?.({ top: list.current.scrollHeight, behavior })
    following.current = true
    setBehind(false)
  }

  const follow = useCallback(() => {
    if (following.current) list.current?.scrollTo?.({ top: list.current.scrollHeight })
  }, [])

  useEffect(() => {
    following.current = true
  }, [selectedId])

  useEffect(() => {
    // The user's own message is always shown, everything else only when already at the end.
    if (following.current || messages.at(-1)?.sender === 'user') jump('auto')
    else if (messages.length) setBehind(true)
  }, [messages, agentState])

  return (
    <>
      <div
        className="messages"
        ref={list}
        aria-live="polite"
        aria-busy={loading}
        onScroll={(event) => {
          const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
          following.current = scrollHeight - scrollTop - clientHeight < NEAR_BOTTOM_PX
          if (following.current) setBehind(false)
        }}
      >
        {loading ? (
          <Loading label={t('chat.loading')} />
        ) : messages.length === 0 ? (
          <Welcome />
        ) : (
          messages.map((message) => <Message key={message.id} message={message} />)
        )}
        {!loading && <PartialAnswer onGrow={follow} />}
      </div>
      {behind && (
        <Button className="jump-to-latest" icon="down" onClick={() => jump('smooth')}>
          {t('chat.latest')}
        </Button>
      )}
    </>
  )
}
