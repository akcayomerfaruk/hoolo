import { useState } from 'react'
import type { CSSProperties } from 'react'

import { t } from '../../i18n'
import { Button, NumberInput, Segmented, TextInput } from '../../ui/controls'
import { Card } from '../../ui/layout'
import { focusStore, startFocus, stopFocus } from './store'
import { useRemaining } from './useRemaining'

const LENGTHS = { short: [15, 3], usual: [25, 5], long: [50, 10] } as const
type Length = keyof typeof LENGTHS

function Running() {
  const { focus, held } = focusStore.useFields('focus', 'held')
  const left = useRemaining(focus)
  const whole = (focus.phase === 'break' ? focus.break_minutes : focus.minutes) * 60
  const done = Math.min(100, Math.max(0, 100 - (left / whole) * 100))
  return (
    <div className="focus-running">
      <div
        className="focus-clock"
        style={{ '--done': `${done}%` } as CSSProperties}
        role="timer"
        aria-label={t(focus.phase === 'break' ? 'focus.break' : 'focus.title')}
      >
        <strong>
          {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
        </strong>
      </div>
      <div>
        <strong>
          {focus.phase === 'break' ? t('focus.break') : focus.goal || t('focus.running')}
        </strong>
        {focus.rounds > 1 && (
          <p>{t('focus.round', { round: focus.round, rounds: focus.rounds })}</p>
        )}
        {focus.phase === 'focus' && (
          <p>{held.length ? t('focus.waiting', { count: held.length }) : t('focus.quiet')}</p>
        )}
        <Button icon="stop" onClick={() => void stopFocus()}>
          {t('focus.stop')}
        </Button>
      </div>
    </div>
  )
}

export function FocusCard() {
  const phase = focusStore.use((state) => state.focus.phase)
  const [length, setLength] = useState<Length>('usual')
  const [rounds, setRounds] = useState(1)
  const [goal, setGoal] = useState('')
  const [minutes, breakMinutes] = LENGTHS[length]

  return (
    <Card
      title={t('focus.title')}
      icon="clock"
      description={phase === 'idle' ? t('focus.text') : undefined}
    >
      {phase !== 'idle' ? (
        <Running />
      ) : (
        <form
          className="focus-form"
          onSubmit={(event) => {
            event.preventDefault()
            void startFocus(minutes, breakMinutes, rounds, goal).then(() => setGoal(''))
          }}
        >
          <TextInput
            value={goal}
            maxLength={120}
            placeholder={t('focus.goal')}
            aria-label={t('focus.goal')}
            onChange={(event) => setGoal(event.target.value)}
          />
          <div>
            <Segmented<Length>
              value={length}
              label={t('focus.length')}
              onChange={setLength}
              options={(Object.keys(LENGTHS) as Length[]).map((value) => ({
                value,
                label: t('focus.minutes', { count: LENGTHS[value][0] }),
              }))}
            />
            <NumberInput
              value={rounds}
              min={1}
              max={12}
              unit={t('focus.rounds')}
              label={t('focus.rounds')}
              onChange={setRounds}
            />
          </div>
          <Button type="submit" variant="primary" icon="play">
            {t('focus.start')}
          </Button>
        </form>
      )}
    </Card>
  )
}
