import { useEffect, useRef, useState } from 'react'

import type { Word } from '../../core/types'
import { t } from '../../i18n'
import { Button } from '../../ui/controls'

/** The word with its sentence; the meaning comes when the user has thought about it. */
export function Question({ word, onAnswer }: { word: Word; onAnswer: (known: boolean) => void }) {
  const [shown, setShown] = useState(false)
  const next = useRef<HTMLButtonElement>(null)
  useEffect(() => next.current?.focus({ preventScroll: true }), [shown])

  return (
    <div className="question">
      <strong lang={word.language || undefined}>{word.term}</strong>
      {word.sentence && <p lang={word.language || undefined}>{word.sentence}</p>}
      {shown ? (
        <>
          <p className="question-meaning" role="status">
            {word.meaning}
            {word.translation && <small>{word.translation}</small>}
          </p>
          <div className="button-row">
            <Button onClick={() => onAnswer(false)}>{t('review.forgotten')}</Button>
            <Button ref={next} variant="primary" onClick={() => onAnswer(true)}>
              {t('review.known')}
            </Button>
          </div>
        </>
      ) : (
        <div className="button-row">
          <Button ref={next} variant="primary" onClick={() => setShown(true)}>
            {t('words.show_meaning')}
          </Button>
        </div>
      )}
    </div>
  )
}
