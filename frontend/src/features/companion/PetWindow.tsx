import { useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent, PointerEvent } from 'react'

import { client } from '../../core/client'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import type { Word } from '../../core/types'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { showError } from '../../ui/feedback'
import { respond, toolStore } from '../approvals/store'
import { Markdown } from '../chat/Markdown'
import {
  addDocuments,
  attachPointed,
  cancelDictation,
  chatStore,
  finishDictation,
  removeDocument,
  sendMessage,
  startDictation,
} from '../chat/store'
import { controlStore } from '../control/store'
import { focusStore } from '../focus/store'
import { useRemaining } from '../focus/useRemaining'
import { Player } from '../home/Player'
import { settingsStore } from '../settings/store'
import { noteAsked } from '../words/asking'
import { Question } from '../words/Question'
import { dueWords } from '../words/review'
import { reviewWord } from '../words/store'
import type { CompanionState } from './companion'
import { Figure } from './Figure'
import type { Mood } from './Figure'
import { WritingPanel } from './WritingPanel'
import type { TakenText } from './WritingPanel'

const DRAG_FROM = 4
const HAPPY_MS = 2_500
/** After a spoken conversation the answer stays readable for a while. */
const CLOSE_AFTER_MS = 12_000
const FOCUS_LOOK_MS = 10_000
/** The panel waits this long for the word at most. */
const READ_MS = 700
/** A second click soon after the panel opened was meant to open it, not to close it. */
const KEEP_OPEN_MS = 1_500
/** A word nobody answers goes away again. */
const QUESTION_MS = 90_000

const RESTING: CompanionState = {
  state: 'IDLE',
  muted: false,
  error: null,
  looking: false,
  ear: false,
  recording: false,
  controlling: false,
}

const LIVE_MOODS: Partial<Record<CompanionState['state'], Mood>> = {
  LISTENING: 'listening',
  INTERRUPTED: 'listening',
  RESPONDING: 'speaking',
  CONNECTING: 'thinking',
  RECONNECTING: 'thinking',
  TOOL_RUNNING: 'thinking',
  ERROR: 'sad',
}

const MOOD_TEXTS: Record<Mood, MessageKey> = {
  idle: 'pet.idle',
  listening: 'pet.listening',
  thinking: 'chat.thinking',
  speaking: 'live.responding',
  asking: 'pet.asking',
  happy: 'pet.saved',
  sad: 'live.error',
}

type Pointed = { id: string | null; term: string; sentence: string; source: string }

/** Hold and move, or press. The window itself is moved by the desktop shell. */
function useDragging(onPress: (times: number) => void) {
  const start = useRef<{ x: number; y: number } | null>(null)
  const moved = useRef(false)
  return {
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      if (event.button !== 0) return
      event.currentTarget.setPointerCapture?.(event.pointerId)
      start.current = { x: event.screenX, y: event.screenY }
      moved.current = false
    },
    onPointerMove: (event: PointerEvent<HTMLElement>) => {
      if (!start.current) return
      if (!moved.current) {
        if (
          Math.hypot(event.screenX - start.current.x, event.screenY - start.current.y) < DRAG_FROM
        )
          return
        moved.current = true
        window.hooloDesktop?.movePet('start')
      }
      window.hooloDesktop?.movePet('move')
    },
    onPointerUp: () => {
      if (start.current && moved.current) window.hooloDesktop?.movePet('end')
      start.current = null
    },
    onClick: (event: { detail: number }) => {
      if (!moved.current) onPress(event.detail)
      moved.current = false
    },
  }
}

function Approval() {
  const approval = toolStore.use((state) => state.approval)
  if (!approval) return null
  return (
    <section className="pet-approval" role="alertdialog" aria-label={t('approval.title')}>
      <strong>{t('approval.title')}</strong>
      <p>{approval.summary}</p>
      <div className="button-row">
        <Button onClick={() => void respond(false)}>{t('approval.deny')}</Button>
        <Button
          variant={approval.risk === 'delete' ? 'danger' : 'primary'}
          onClick={() => void respond(true)}
        >
          {t('approval.allow')}
        </Button>
      </div>
    </section>
  )
}

/** The companion in the corner: a figure that shows what Hoolo is doing, and a small panel to ask. */
export function PetWindow() {
  const [layout, setLayout] = useState({ open: false, left: true, above: true })
  const [live, setLive] = useState(RESTING)
  const [happy, setHappy] = useState(false)
  /** Clicked, but the panel is not there yet. */
  const [called, setCalled] = useState(false)
  const [text, setText] = useState('')
  const [pointed, setPointed] = useState<Pointed | null>(null)
  /** The text taken from another program; instead of the conversation. */
  const [taken, setTaken] = useState<TakenText | null>(null)
  /** A saved word to remember; instead of the conversation. */
  const [question, setQuestion] = useState<Word | null>(null)
  /** Only what happened since the panel was opened is shown. */
  const [firstShown, setFirstShown] = useState(Number.POSITIVE_INFINITY)
  const { messages, agentState, attachments, dictation } = chatStore.useFields(
    'messages',
    'agentState',
    'attachments',
    'dictation',
  )
  const approval = toolStore.use((state) => state.approval)
  const control = controlStore.use((state) => state.control)
  const focus = focusStore.use((state) => state.focus)
  const desktop = settingsStore.use((state) => state.desktop)
  const online = client.status.use((state) => state.value === 'online')
  const input = useRef<HTMLInputElement>(null)
  const answers = useRef<HTMLDivElement>(null)
  const latest = useRef({ open: false, talking: false })
  const openedAt = useRef(0)

  const talking = live.state !== 'IDLE' && live.state !== 'ERROR'
  latest.current = { open: layout.open, talking }
  const busy = agentState === 'THINKING'
  const shown = messages.slice(firstShown).filter((message) => message.sender !== 'tool')
  const mood: Mood = approval
    ? 'asking'
    : happy
      ? 'happy'
      : talking
        ? (LIVE_MOODS[live.state] ?? 'listening')
        : dictation !== 'off'
          ? 'listening'
          : busy || control
            ? 'thinking'
            : agentState === 'SPEAKING'
              ? 'speaking'
              : live.state === 'ERROR'
                ? 'sad'
                : 'idle'

  const open = useCallback((focus: boolean, small = false) => {
    if (!latest.current.open) setFirstShown(chatStore.get().messages.length)
    if (!small) setQuestion(null)
    window.hooloDesktop?.openPet({ open: true, focus, ...(small && { small }) })
  }, [])
  const close = useCallback(() => window.hooloDesktop?.openPet({ open: false }), [])

  /** The selection, and the word under the mouse unless the mouse is on the figure. */
  const look = useCallback(async (withWord: boolean) => {
    try {
      const found = await client.request<Pointed>('screen.pointed', { with_word: withWord })
      setPointed(found.id ? found : null)
      if (found.id)
        attachPointed({
          key: `pointed-${found.id}`,
          id: found.id,
          name: `“${found.term.length > 40 ? `${found.term.slice(0, 39)}…` : found.term}”`,
        })
    } catch (error) {
      // After a plain click nobody asked for the screen to be read.
      if (withWord) showError(error)
    }
  }, [])

  const askWord = useCallback(async () => {
    const { words } = await client.request<{ words: Word[] }>('words.list')
    const [word] = dueWords(words)
    if (!word || latest.current.open || latest.current.talking) return
    noteAsked()
    setQuestion(word)
    open(false, true)
  }, [open])

  /** First read, then open: the panel could cover the word, and with the keyboard it would take the selection away. */
  const lookAndOpen = useCallback(
    async (withWord: boolean) => {
      await Promise.race([look(withWord), new Promise((resolve) => setTimeout(resolve, READ_MS))])
      open(true)
    },
    [look, open],
  )

  const talk = useCallback(
    async (withWord: boolean) => {
      if (latest.current.talking) return
      if (settingsStore.get().providers?.credentials.gemini_api_key.configured) {
        window.hooloDesktop?.askLive('talk')
        return
      }
      // Without Gemini one question is recorded and answered the ordinary way.
      await look(withWord)
      startDictation({ send: true })
    },
    [look],
  )

  useEffect(() => {
    const bridge = window.hooloDesktop
    if (!bridge) return undefined
    void bridge.getLive().then((state) => state && setLive(state as CompanionState))
    const stops = [
      bridge.onLive((state) => setLive(state as CompanionState)),
      bridge.onPetLayout(setLayout),
      bridge.onPetCalled((by) => {
        if (by === 'word') {
          void askWord().catch(() => undefined)
          return
        }
        if (by === 'text') {
          // Read before the panel takes the keyboard away from the other program.
          void client
            .request<TakenText>('writing.selection')
            .then(setTaken)
            .catch(showError)
            .finally(() => open(true))
          return
        }
        setTaken(null)
        if (by === 'shortcut' && !latest.current.open) {
          void lookAndOpen(true)
          return
        }
        open(by === 'shortcut')
        void talk(true)
      }),
      client.on('words.changed', (payload) => payload.reason !== 'review' && setHappy(true)),
    ]
    return () => stops.forEach((stop) => stop())
  }, [askWord, lookAndOpen, open, talk])

  useEffect(() => {
    if (!happy) return undefined
    const timer = setTimeout(() => setHappy(false), HAPPY_MS)
    return () => clearTimeout(timer)
  }, [happy])

  // A question from Hoolo must be seen wherever the user is.
  useEffect(() => {
    if (approval) open(false)
  }, [approval, open])

  // The panel would cover what Hoolo has to see and press.
  useEffect(() => {
    if (control?.state === 'working') close()
  }, [close, control?.state])

  useEffect(() => {
    if (layout.open) openedAt.current = performance.now()
    if (layout.open && document.hasFocus()) input.current?.focus()
    if (!layout.open) {
      setPointed(null)
      setTaken(null)
      setQuestion(null)
      setText('')
    }
  }, [layout.open])

  useEffect(() => {
    if (!question) return undefined
    const timer = setTimeout(close, QUESTION_MS)
    return () => clearTimeout(timer)
  }, [close, question])

  useEffect(() => {
    answers.current?.scrollTo({ top: answers.current.scrollHeight })
  }, [shown.length, busy, approval])

  // The end of a spoken conversation: leave the screen to the user's own program again.
  const wasTalking = useRef(false)
  useEffect(() => {
    const ended = wasTalking.current && live.state === 'IDLE'
    wasTalking.current = talking
    if (!ended) return undefined
    const timer = setTimeout(() => {
      if (
        !document.hasFocus() &&
        !document.querySelector('.pet:hover') &&
        !toolStore.get().approval
      )
        close()
    }, CLOSE_AFTER_MS)
    return () => clearTimeout(timer)
  }, [close, live.state, talking])

  const ask = async (question: string) => {
    if (talking) {
      window.hooloDesktop?.askLive('say', question)
      return true
    }
    return sendMessage(question)
  }
  const answer = (known: boolean) => {
    if (question) void reviewWord(question.id, known)
    if (known) setHappy(true)
    close()
  }
  const submit = async () => {
    if (text.trim() && (await ask(text))) setText('')
  }

  const dragging = useDragging((times) => {
    if (times === 2) {
      open(true)
      void talk(false)
    } else if (layout.open) {
      if (performance.now() - openedAt.current > KEEP_OPEN_MS) close()
    } else if (!called) {
      setCalled(true)
      void lookAndOpen(false).finally(() => setCalled(false))
    }
  })
  const drop = (event: DragEvent) => {
    event.preventDefault()
    const paths = [...event.dataTransfer.files]
      .map((file) => window.hooloDesktop?.pathForFile(file) ?? '')
      .filter(Boolean)
    if (!paths.length) return
    open(true)
    void addDocuments(paths)
  }

  const minutesLeft = Math.ceil(useRemaining(focus, FOCUS_LOOK_MS) / 60)
  const focused = focus.phase !== 'idle' && minutesLeft > 0
  const resting = live.recording
    ? t('recording.running')
    : live.ear
      ? t('pet.waiting')
      : focus.phase === 'focus' && focused
        ? t('focus.left', { minutes: minutesLeft })
        : t(MOOD_TEXTS.idle)
  const status =
    live.state === 'ERROR' && live.error
      ? live.error
      : control && !approval
        ? t('control.running', { program: control.program })
        : mood === 'idle'
          ? resting
          : t(MOOD_TEXTS[mood])
  const wasAnswered = pointed && !busy && shown.some((message) => message.sender === 'hoolo')
  const waitsForQuestion = attachments.some((item) => item.key.startsWith('pointed'))

  return (
    <main
      className={`pet ${layout.open ? 'is-open' : ''} ${layout.left ? 'opens-left' : 'opens-right'} ${layout.above ? 'opens-above' : 'opens-below'} pet-${desktop?.petSize ?? 'medium'}`}
      onDragOver={(event) => event.preventDefault()}
      onDrop={drop}
      onKeyDown={(event) => event.key === 'Escape' && layout.open && close()}
    >
      {layout.open && (
        <section className="pet-panel" aria-label="Hoolo">
          <header>
            <p role="status">
              {!online
                ? t('connection.offline')
                : question
                  ? t('review.remember')
                  : taken
                    ? t('writing.title')
                    : status}
            </p>
            <IconButton
              icon="external"
              label={t('quick.open')}
              onClick={() => window.hooloDesktop?.showMain(question ? 'words/review' : 'chat')}
            />
            <IconButton icon="close" label={t('common.close')} onClick={close} />
          </header>
          {live.looking && (
            <p className="pet-looking">
              <Icon name="eye" size={15} />
              {t('live.looking')}
            </p>
          )}
          {question ? (
            <div className="pet-question">
              <Approval />
              <Question key={question.id} word={question} onAnswer={answer} />
            </div>
          ) : taken ? (
            <>
              <Approval />
              <WritingPanel key={taken.id} taken={taken} />
            </>
          ) : (
            <>
              <div className="pet-answers" ref={answers} aria-live="polite">
                {shown.length === 0 && !approval && (
                  <p className="hint">{t(talking ? 'pet.hint_talking' : 'pet.hint')}</p>
                )}
                {shown.map((message) => (
                  <div key={message.id} className={`pet-message pet-message-${message.sender}`}>
                    {message.sender === 'user' ? message.text : <Markdown content={message.text} />}
                  </div>
                ))}
                {busy && (
                  <div className="thinking" role="status" aria-label={t('chat.thinking')}>
                    <i />
                    <i />
                    <i />
                  </div>
                )}
                <Approval />
              </div>
              {attachments.length > 0 && (
                <ul className="pet-chips">
                  {attachments.map((item) => (
                    <li key={item.key}>
                      <span title={item.key.startsWith('pointed') ? pointed?.sentence : undefined}>
                        {item.name}
                      </span>
                      <IconButton
                        icon="close"
                        label={t('common.remove')}
                        onClick={() => removeDocument(item)}
                      />
                    </li>
                  ))}
                </ul>
              )}
              {!talking && !busy && (waitsForQuestion || wasAnswered) && (
                <div className="pet-suggestions">
                  {waitsForQuestion ? (
                    <>
                      <Button onClick={() => void ask(t('pet.ask_meaning'))}>
                        {t('pet.meaning')}
                      </Button>
                      <Button onClick={() => void ask(t('pet.ask_translation'))}>
                        {t('pet.translate')}
                      </Button>
                      <Button icon="book" onClick={() => void ask(t('pet.ask_save_new'))}>
                        {t('common.save')}
                      </Button>
                    </>
                  ) : (
                    <Button
                      icon="book"
                      onClick={() => {
                        setPointed(null)
                        void ask(t('pet.ask_save'))
                      }}
                    >
                      {t('pet.save')}
                    </Button>
                  )}
                </div>
              )}
              <Player small />
              {dictation !== 'off' ? (
                <div className="pet-write">
                  <span className="pet-dictating" role="status">
                    {t(dictation === 'finishing' ? 'dictation.finishing' : 'dictation.listening')}
                  </span>
                  <IconButton
                    icon="close"
                    label={t('dictation.cancel')}
                    onClick={cancelDictation}
                  />
                  <IconButton
                    icon="send"
                    label={t('dictation.send')}
                    onClick={() => finishDictation(true)}
                  />
                </div>
              ) : (
                <form
                  className="pet-write"
                  onSubmit={(event) => {
                    event.preventDefault()
                    void submit()
                  }}
                >
                  <input
                    ref={input}
                    value={text}
                    placeholder={t(online ? 'quick.ask' : 'chat.waiting')}
                    aria-label={t('quick.ask')}
                    onChange={(event) => setText(event.target.value)}
                  />
                  {talking ? (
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
                  ) : (
                    <IconButton
                      icon="wave"
                      label={t('pet.talk')}
                      disabled={!online}
                      onClick={() => void talk(false)}
                    />
                  )}
                </form>
              )}
            </>
          )}
        </section>
      )}
      <button
        type="button"
        className={`pet-figure ${called ? 'is-called' : ''}`}
        aria-label={`Hoolo: ${status}`}
        aria-expanded={layout.open}
        title={layout.open ? undefined : t('pet.tip')}
        onContextMenu={(event) => {
          event.preventDefault()
          window.hooloDesktop?.showPetMenu()
        }}
        {...dragging}
      >
        <Figure kind={desktop?.petKind ?? 'logo'} picture={desktop?.petPicture} mood={mood} />
        {control ? (
          <span className="pet-mark is-looking">
            <Icon name="hand" size={13} />
          </span>
        ) : live.recording ? (
          <span className="pet-mark is-recording" />
        ) : live.looking ? (
          <span className="pet-mark is-looking">
            <Icon name="eye" size={13} />
          </span>
        ) : (
          live.ear && (
            <span className="pet-mark">
              <Icon name="mic" size={13} />
            </span>
          )
        )}
        {focused && (
          <span
            className={`pet-focus ${focus.phase === 'break' ? 'is-break' : ''}`}
            aria-hidden="true"
          >
            {minutesLeft}
          </span>
        )}
      </button>
    </main>
  )
}
