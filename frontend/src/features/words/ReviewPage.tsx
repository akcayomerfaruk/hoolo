import { useState } from 'react'

import { navigate } from '../../core/route'
import type { Word } from '../../core/types'
import { t } from '../../i18n'
import { Button } from '../../ui/controls'
import { EmptyState, Loading, Meter, Page } from '../../ui/layout'
import { MyFigure } from '../companion/MyFigure'
import { Question } from './Question'
import { dueWords } from './review'
import { reviewWord, wordStore } from './store'

/** One word after the other. What was not known comes once more at the end. */
export function ReviewPage() {
  const loaded = wordStore.use((state) => state.loaded)
  return (
    <Page
      title={t('review.title')}
      description={t('review.text')}
      actions={<Button onClick={() => navigate('words')}>{t('common.close')}</Button>}
    >
      {loaded ? <Round /> : <Loading label={t('common.loading')} />}
    </Page>
  )
}

function Round() {
  const [queue, setQueue] = useState<Word[]>(() => dueWords(wordStore.get().words))
  const [whole] = useState(queue.length)
  const [again, setAgain] = useState<Set<number>>(new Set())
  const [known, setKnown] = useState(0)
  const word = queue[0]

  if (!whole)
    return (
      <EmptyState icon="book" title={t('review.nothing')}>
        {t('review.nothing_text')}
      </EmptyState>
    )
  if (!word) {
    return (
      <div className="review-end">
        <MyFigure mood="happy" />
        <h2>{t('review.done')}</h2>
        <p>{t('review.result', { known, count: whole })}</p>
        <Button variant="primary" onClick={() => navigate('words')}>
          {t('common.done')}
        </Button>
      </div>
    )
  }
  const answer = (isKnown: boolean) => {
    const repeated = again.has(word.id)
    // The second time is only practice: tomorrow it is asked again anyway.
    if (!repeated) void reviewWord(word.id, isKnown)
    if (isKnown && !repeated) setKnown((count) => count + 1)
    if (!isKnown && !repeated) setAgain((ids) => new Set(ids).add(word.id))
    setQueue(([, ...rest]) => (!isKnown && !repeated ? [...rest, word] : rest))
  }
  const asked = whole - queue.filter((item) => !again.has(item.id)).length
  return (
    <div className="review">
      <Meter value={(asked / whole) * 100} label={t('review.title')} />
      <Question key={`${word.id}-${again.has(word.id)}`} word={word} onAnswer={answer} />
    </div>
  )
}
