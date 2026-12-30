import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { DragEvent } from 'react'

import { client } from '../../core/client'
import type { Word } from '../../core/types'
import { t } from '../../i18n'
import { IconButton } from '../../ui/controls'
import { showError } from '../../ui/feedback'
import { Icon } from '../../ui/Icon'
import { toolStore } from '../approvals/store'
import { addDocuments, attachPointed, chatStore, sendMessage, startDictation } from '../chat/store'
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
import { isTalking, MOOD_TEXTS, moodOf, RESTING, useDragging } from './pet'
import type { Pointed } from './pet'
import { PetAnswers, PetApproval } from './PetAnswers'
import { PetFigure } from './PetFigure'
import { PetAttachments, PetSuggestions } from './PetSuggestions'
import { PetWrite } from './PetWrite'
import { WritingPanel } from './WritingPanel'
import type { TakenText } from './WritingPanel'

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
  const { messages, agentState, dictation } = chatStore.useFields(
    'messages',
    'agentState',
    'dictation',
  )
  const approval = toolStore.use((state) => state.approval)
  const control = controlStore.use((state) => state.control)
  const focus = focusStore.use((state) => state.focus)
  const desktop = settingsStore.use((state) => state.desktop)
  const online = client.status.use((state) => state.value === 'online')
  const input = useRef<HTMLInputElement>(null)
  const latest = useRef({ open: false, talking: false })
  const openedAt = useRef(0)

  const talking = isTalking(live)
  latest.current = { open: layout.open, talking }
  const busy = agentState === 'THINKING'
  const shown = useMemo(
    () => messages.slice(firstShown).filter((message) => message.sender !== 'tool'),
    [messages, firstShown],
  )
  const mood = moodOf(live, {
    asking: approval !== null,
    happy,
    listening: dictation !== 'off',
    working: busy || control !== null,
    speaking: agentState === 'SPEAKING',
  })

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
  const wasAnswered = Boolean(pointed) && shown.some((message) => message.sender === 'hoolo')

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
              <PetApproval />
              <Question key={question.id} word={question} onAnswer={answer} />
            </div>
          ) : taken ? (
            <>
              <PetApproval />
              <WritingPanel key={taken.id} taken={taken} />
            </>
          ) : (
            <>
              <PetAnswers messages={shown} talking={talking} />
              <PetAttachments pointed={pointed} />
              {!talking && !busy && (
                <PetSuggestions
                  answered={wasAnswered}
                  onAsk={(question) => void ask(question)}
                  onSave={() => {
                    setPointed(null)
                    void ask(t('pet.ask_save'))
                  }}
                />
              )}
              <Player small />
              <PetWrite
                text={text}
                live={live}
                input={input}
                onText={setText}
                onSubmit={() => void submit()}
                onTalk={() => void talk(false)}
              />
            </>
          )}
        </section>
      )}
      <PetFigure
        open={layout.open}
        called={called}
        mood={mood}
        status={status}
        live={live}
        focus={focused ? { minutes: minutesLeft, isBreak: focus.phase === 'break' } : null}
        {...dragging}
      />
    </main>
  )
}
