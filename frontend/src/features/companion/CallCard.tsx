import { useEffect } from 'react'

import { t } from '../../i18n'
import { Button, Segmented, Switch } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { Card, Row } from '../../ui/layout'
import { settingsStore, updateDesktop } from '../settings/store'
import { CALLS_TO_TEACH } from './call'
import { earStore, forgetTaughtCall, stopTeaching, teachCall } from './companion'
import { Figure } from './Figure'

/** The user says the call three times; Hoolo remembers how it sounds. */
function Teaching({ count }: { count: number }) {
  const { failed, odd } = earStore.useFields('failed', 'odd')
  return (
    <div className="call-teaching">
      <ol aria-hidden="true">
        {Array.from({ length: CALLS_TO_TEACH }, (_, index) => (
          <li key={index} className={index < count ? 'is-done' : index === count ? 'is-next' : ''}>
            {index < count ? <Icon name="check" size={16} /> : index + 1}
          </li>
        ))}
      </ol>
      <p role="status">
        {failed
          ? t('live.no_microphone')
          : odd
            ? t('call.odd')
            : t(count === 0 ? 'call.say_first' : 'call.say_again')}
      </p>
      <Button onClick={stopTeaching}>{t('common.cancel')}</Button>
    </div>
  )
}

function Trying() {
  const { calls, failed, open } = earStore.useFields('calls', 'failed', 'open')
  return (
    <div className="snap-test" role="status">
      <Figure kind="logo" mood={calls > 0 ? 'happy' : open ? 'listening' : 'idle'} />
      <p>
        {failed
          ? t('live.no_microphone')
          : calls > 0
            ? t('call.heard', { count: calls })
            : t('call.try')}
      </p>
    </div>
  )
}

/** Calling Hoolo by voice, with whatever words the user likes. */
export function CallCard() {
  const desktop = settingsStore.use((state) => state.desktop)
  const { teaching, taught } = earStore.useFields('teaching', 'taught')
  useEffect(() => stopTeaching, [])
  if (!desktop) return null

  const change = (callEnabled: boolean) => {
    if (callEnabled && !taught.length) teachCall()
    else if (!callEnabled) stopTeaching()
    void updateDesktop({ callEnabled })
  }

  return (
    <Card
      title={t('call.title')}
      description={t('call.text')}
      actions={<Switch checked={desktop.callEnabled} label={t('call.title')} onChange={change} />}
    >
      {teaching ? (
        <Teaching count={teaching.length} />
      ) : (
        desktop.callEnabled &&
        (taught.length ? (
          <>
            <Row title={t('snap.sensitivity')} description={t('call.sensitivity_text')}>
              <Segmented
                value={desktop.callSensitivity}
                label={t('snap.sensitivity')}
                onChange={(callSensitivity) => void updateDesktop({ callSensitivity })}
                options={[
                  { value: 'low', label: t('snap.low') },
                  { value: 'medium', label: t('snap.medium') },
                  { value: 'high', label: t('snap.high') },
                ]}
              />
            </Row>
            <Row title={t('call.yours')} description={t('call.yours_text')}>
              <Button onClick={teachCall}>{t('call.teach_again')}</Button>
              <Button
                onClick={() => {
                  forgetTaughtCall()
                  void updateDesktop({ callEnabled: false })
                }}
              >
                {t('call.forget')}
              </Button>
            </Row>
            <Trying />
          </>
        ) : (
          <Button variant="primary" icon="mic" onClick={teachCall}>
            {t('call.teach')}
          </Button>
        ))
      )}
    </Card>
  )
}
