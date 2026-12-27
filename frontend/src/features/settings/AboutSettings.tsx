import { useState } from 'react'

import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button } from '../../ui/controls'
import { attempt } from '../../ui/feedback'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Card } from '../../ui/layout'
import { Figure } from '../companion/Figure'
import { checkForUpdate } from './store'
import type { UpdateInfo } from './store'

const PROMISES: Array<[IconName, MessageKey]> = [
  ['home', 'about.privacy_local'],
  ['cloud', 'about.privacy_gemini'],
  ['shield', 'about.privacy_none'],
  ['key', 'about.privacy_keys'],
]

export function AboutSettings() {
  const [update, setUpdate] = useState<UpdateInfo | null>(null)
  const [checking, setChecking] = useState(false)
  const check = async () => {
    setChecking(true)
    await attempt(async () => setUpdate(await checkForUpdate()))
    setChecking(false)
  }
  const state = !update
    ? t('about.version', { version: window.hooloDesktop?.version ?? '1.0.0' })
    : update.available
      ? t('about.available', { version: update.latest ?? '' })
      : t(update.latest ? 'about.latest' : 'about.no_release')
  return (
    <>
      <Card>
        <div className="about-head">
          <Figure kind="logo" />
          <div>
            <h2>Hoolo</h2>
            <p role="status">{state}</p>
          </div>
          {update?.available && update.url ? (
            <Button
              variant="primary"
              icon="external"
              onClick={() => void window.hooloDesktop?.openExternalUrl(update.url!)}
            >
              {t('about.open_release')}
            </Button>
          ) : (
            <Button icon="refresh" busy={checking} onClick={() => void check()}>
              {t('about.check')}
            </Button>
          )}
        </div>
      </Card>
      <Card title={t('about.privacy')}>
        <ul className="bullets">
          {PROMISES.map(([icon, text]) => (
            <li key={text}>
              <span className="icon-tile">
                <Icon name={icon} size={20} />
              </span>
              {t(text)}
            </li>
          ))}
        </ul>
      </Card>
      <p className="about-source">{t('about.cities')}</p>
    </>
  )
}
