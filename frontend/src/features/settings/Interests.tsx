import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import type { Interests as Liked, NewsTopic } from '../../core/types'
import { t } from '../../i18n'
import { Chips, Field, TagInput } from '../../ui/controls'
import { attempt } from '../../ui/feedback'
import { Card } from '../../ui/layout'

const TOPICS: NewsTopic[] = [
  'world',
  'economy',
  'technology',
  'science',
  'health',
  'sports',
  'culture',
  'games',
]

/** What the news briefing is made of. */
export function Interests() {
  const [liked, setLiked] = useState<Liked | null>(null)

  useEffect(
    () =>
      client.whenOnline(
        () =>
          void attempt(async () => {
            const { interests } = await client.request<{ interests: Liked }>('interests.get')
            setLiked(interests)
          }),
      ),
    [],
  )

  if (!liked) return null
  const update = (changes: Partial<Liked>) => {
    const next = { ...liked, ...changes }
    setLiked(next)
    void attempt(async () => {
      const { interests } = await client.request<{ interests: Liked }>('interests.update', next)
      setLiked(interests)
    })
  }

  return (
    <Card title={t('interests.title')} icon="sparkle" description={t('interests.text')}>
      <div className="setup-panel">
        <Chips
          label={t('interests.topics')}
          options={TOPICS.map((topic) => ({ value: topic, label: t(`topic.${topic}`) }))}
          chosen={liked.topics}
          onChange={(topics) => update({ topics })}
        />
        <div className="field-pair">
          <Field label={t('interests.words')} hint={t('interests.words_hint')}>
            {(id) => (
              <TagInput
                id={id}
                values={liked.words}
                label={t('interests.words')}
                placeholder={t('common.type_and_enter')}
                onChange={(words) => update({ words })}
              />
            )}
          </Field>
          <Field label={t('interests.excluded')} hint={t('interests.excluded_hint')}>
            {(id) => (
              <TagInput
                id={id}
                values={liked.excluded}
                label={t('interests.excluded')}
                placeholder={t('common.type_and_enter')}
                onChange={(excluded) => update({ excluded })}
              />
            )}
          </Field>
        </div>
      </div>
    </Card>
  )
}
