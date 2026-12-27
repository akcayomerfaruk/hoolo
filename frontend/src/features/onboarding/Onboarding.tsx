import { useState } from 'react'

import type { Language } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, OptionCard } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Disclosure, Keys } from '../../ui/layout'
import type { Mood } from '../companion/Figure'
import { FigureChoice } from '../companion/FigureChoice'
import { MyFigure } from '../companion/MyFigure'
import { PlaceFields } from '../places/PlaceChoice'
import { AiChoice } from '../settings/AiSettings'
import { ThemeChoice } from '../settings/AppearanceSettings'
import { settingsStore, updateGeneral } from '../settings/store'
import { SpeechModels, VoiceList } from '../settings/VoiceSettings'

const STEPS: Array<{
  id: 'welcome' | 'look' | 'ai' | 'voice' | 'ready'
  label: MessageKey
  mood: Mood
}> = [
  { id: 'welcome', label: 'onboarding.step_welcome', mood: 'happy' },
  { id: 'look', label: 'settings.appearance', mood: 'idle' },
  { id: 'ai', label: 'settings.ai', mood: 'thinking' },
  { id: 'voice', label: 'settings.voice', mood: 'speaking' },
  { id: 'ready', label: 'onboarding.step_ready', mood: 'happy' },
]
const LANGUAGES: Array<{ id: Language; name: string }> = [
  { id: 'tr', name: 'Türkçe' },
  { id: 'en', name: 'English' },
]

function Welcome() {
  const language = settingsStore.use((state) => state.general?.language)
  return (
    <>
      <h1>{t('onboarding.welcome')}</h1>
      <p>{t('onboarding.welcome_text')}</p>
      <h2>{t('onboarding.language')}</h2>
      <div className="option-grid" role="radiogroup" aria-label={t('general.language')}>
        {LANGUAGES.map((item) => (
          <OptionCard
            key={item.id}
            title={item.name}
            checked={language === item.id}
            onSelect={() => void updateGeneral({ language: item.id })}
          />
        ))}
      </div>
      <h2>{t('onboarding.city')}</h2>
      <PlaceFields />
    </>
  )
}

function Look() {
  const desktop = settingsStore.use((state) => state.desktop !== null)
  return (
    <>
      <h1>{t('onboarding.look')}</h1>
      <p>{t('onboarding.look_text')}</p>
      {desktop && (
        <>
          <h2>{t('pet.character')}</h2>
          <FigureChoice />
        </>
      )}
      <h2>{t('appearance.theme')}</h2>
      <ThemeChoice />
    </>
  )
}

function Tip({
  icon,
  title,
  text,
  shortcut,
}: {
  icon: IconName
  title: string
  text: string
  shortcut?: string
}) {
  return (
    <li>
      <span className="icon-tile">
        <Icon name={icon} size={20} />
      </span>
      <div>
        <strong>{title}</strong>
        <span>{text}</span>
      </div>
      {shortcut && <Keys shortcut={shortcut} />}
    </li>
  )
}

function Ready({ aiReady }: { aiReady: boolean }) {
  const desktop = settingsStore.use((state) => state.desktop)
  return (
    <>
      <h1>{t(aiReady ? 'onboarding.ready' : 'onboarding.almost')}</h1>
      <p>{t(aiReady ? 'onboarding.ready_text' : 'onboarding.almost_text')}</p>
      <ul className="tip-list">
        <Tip
          icon="bolt"
          title={t('onboarding.tip_quick')}
          text={t('onboarding.tip_quick_text')}
          shortcut={desktop?.quickShortcut}
        />
        <Tip
          icon="paw"
          title={t('onboarding.tip_word')}
          text={t('onboarding.tip_word_text')}
          shortcut={desktop?.petShortcut}
        />
        <Tip icon="clip" title={t('onboarding.tip_files')} text={t('onboarding.tip_files_text')} />
        <Tip
          icon="clock"
          title={t('onboarding.tip_automation')}
          text={t('onboarding.tip_automation_text')}
        />
      </ul>
    </>
  )
}

/** Five short steps on the first start. Everything can be skipped and changed later. */
export function Onboarding() {
  const [index, setIndex] = useState(0)
  const [finishing, setFinishing] = useState(false)
  const step = STEPS[index]
  const aiReady = settingsStore.use(
    (state) =>
      state.providers?.groups.llm.some((option) => option.selected && option.status === 'ready') ??
      false,
  )

  const finish = async () => {
    setFinishing(true)
    await updateGeneral({ onboarding_completed: true })
    setFinishing(false)
  }

  return (
    <section className="onboarding" aria-label={t('onboarding.title')}>
      <aside className="onboarding-side">
        <MyFigure mood={step.mood} />
        <ol
          className="onboarding-steps"
          aria-label={t('onboarding.progress', { step: index + 1, count: STEPS.length })}
        >
          {STEPS.map(({ id, label }, position) => (
            <li
              key={id}
              className={position < index ? 'is-done' : ''}
              aria-current={position === index ? 'step' : undefined}
            >
              <span aria-hidden="true">
                {position < index ? <Icon name="check" size={14} /> : position + 1}
              </span>
              {t(label)}
            </li>
          ))}
        </ol>
      </aside>
      <div className="onboarding-main">
        <div className="onboarding-body" key={step.id}>
          {step.id === 'welcome' && <Welcome />}
          {step.id === 'look' && <Look />}
          {step.id === 'ai' && (
            <>
              <h1>{t('onboarding.ai')}</h1>
              <p>{t('onboarding.ai_text')}</p>
              <AiChoice />
            </>
          )}
          {step.id === 'voice' && (
            <>
              <h1>{t('onboarding.voice')}</h1>
              <p>{t('onboarding.voice_text')}</p>
              <VoiceList />
              <Disclosure title={t('onboarding.offline')} note={t('common.optional')}>
                <p className="hint">{t('voice.offline_text')}</p>
                <SpeechModels />
              </Disclosure>
            </>
          )}
          {step.id === 'ready' && <Ready aiReady={aiReady} />}
        </div>
        <footer>
          {index > 0 ? (
            <Button className="button-large" onClick={() => setIndex(index - 1)}>
              {t('common.back')}
            </Button>
          ) : (
            <Button className="button-large" variant="quiet" onClick={() => void finish()}>
              {t('onboarding.skip')}
            </Button>
          )}
          {step.id === 'ready' ? (
            <Button
              className="button-large"
              variant="primary"
              busy={finishing}
              onClick={() => void finish()}
            >
              {t('onboarding.start')}
            </Button>
          ) : (
            <Button
              className="button-large"
              variant={step.id === 'ai' && !aiReady ? 'secondary' : 'primary'}
              onClick={() => setIndex(index + 1)}
            >
              {t(step.id === 'ai' && !aiReady ? 'onboarding.later' : 'common.next')}
            </Button>
          )}
        </footer>
      </div>
    </section>
  )
}
