import { useEffect, useRef, useState } from 'react'

import { client } from '../../core/client'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { attempt, showError } from '../../ui/feedback'

/** What was selected in the other program; without an id nothing was. */
export type TakenText = { id: string | null; text: string; source: string; writable: boolean }
type Task = 'translate' | 'fix' | 'shorten' | 'reply' | 'own'

const TASKS: Array<[Task, MessageKey]> = [
  ['translate', 'writing.translate'],
  ['fix', 'writing.fix'],
  ['shorten', 'writing.shorten'],
  ['reply', 'writing.reply'],
]
const ANSWER_MS = 100_000

/** The text selected in another program: change it here and put it back there. */
export function WritingPanel({ taken }: { taken: TakenText }) {
  const [task, setTask] = useState<Task | null>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState('')
  const [wish, setWish] = useState('')
  const first = useRef<HTMLButtonElement>(null)
  /** Only the answer to the last wish counts. */
  const turn = useRef(0)

  useEffect(() => first.current?.focus(), [])

  if (!taken.id) return <p className="hint pet-note">{t('writing.none')}</p>

  const run = async (next: Task, instruction = '') => {
    const mine = ++turn.current
    setTask(next)
    setBusy(true)
    try {
      // The user's own wish goes on with what is already there.
      const answer = await client.request<{ text: string }>(
        'writing.run',
        {
          selection_id: taken.id,
          task: next,
          instruction,
          text: next === 'own' ? result : '',
        },
        { timeoutMs: ANSWER_MS },
      )
      if (mine === turn.current) {
        setResult(answer.text)
        setWish('')
      }
    } catch (error) {
      if (mine === turn.current) showError(error)
    } finally {
      if (mine === turn.current) setBusy(false)
    }
  }

  const copy = () => attempt(() => navigator.clipboard.writeText(result), t('common.copied'))
  const replace = async () => {
    // The other program needs the keyboard back before anything can be written there.
    window.hooloDesktop?.openPet({ open: false })
    try {
      await client.request('writing.replace', { selection_id: taken.id, text: result })
    } catch (error) {
      window.hooloDesktop?.openPet({ open: true })
      showError(error)
    }
  }

  const canReplace = taken.writable && task !== 'reply'
  return (
    <>
      <div className="writing" aria-busy={busy}>
        <blockquote title={taken.source}>{taken.text}</blockquote>
        <div className="writing-tasks" role="group" aria-label={t('writing.what')}>
          {TASKS.map(([item, label], index) => (
            <Button
              key={item}
              ref={index === 0 ? first : undefined}
              aria-pressed={task === item}
              disabled={busy}
              onClick={() => void run(item)}
            >
              {t(label)}
            </Button>
          ))}
        </div>
        {busy ? (
          <div className="thinking" role="status" aria-label={t('writing.working')}>
            <i />
            <i />
            <i />
          </div>
        ) : (
          result && (
            <>
              <textarea
                className="input"
                aria-label={t('writing.result')}
                value={result}
                onChange={(event) => setResult(event.target.value)}
              />
              <div className="button-row">
                <Button
                  variant={canReplace ? 'secondary' : 'primary'}
                  icon="copy"
                  onClick={() => void copy()}
                >
                  {t('writing.copy')}
                </Button>
                {canReplace && (
                  <Button variant="primary" icon="check" onClick={() => void replace()}>
                    {t('writing.replace')}
                  </Button>
                )}
              </div>
            </>
          )
        )}
      </div>
      <form
        className="pet-write"
        onSubmit={(event) => {
          event.preventDefault()
          if (wish.trim() && !busy) void run('own', wish)
        }}
      >
        <input
          value={wish}
          maxLength={1_000}
          placeholder={t(result ? 'writing.refine' : 'writing.own')}
          aria-label={t(result ? 'writing.refine' : 'writing.own')}
          onChange={(event) => setWish(event.target.value)}
        />
        <IconButton
          icon="send"
          type="submit"
          label={t('writing.send')}
          disabled={busy || !wish.trim()}
        />
      </form>
    </>
  )
}
