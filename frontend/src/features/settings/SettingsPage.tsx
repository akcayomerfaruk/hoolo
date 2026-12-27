import { Fragment } from 'react'
import type { ComponentType } from 'react'

import { navigate, routeStore } from '../../core/route'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Loading } from '../../ui/layout'
import { CompanionSettings } from '../companion/CompanionSettings'
import { AboutSettings } from './AboutSettings'
import { AccountSettings } from './AccountSettings'
import { AiSettings } from './AiSettings'
import { AppearanceSettings } from './AppearanceSettings'
import { DataSettings } from './DataSettings'
import { GeneralSettings } from './GeneralSettings'
import { PrivacySettings } from './PrivacySettings'
import { settingsStore } from './store'
import { VoiceSettings } from './VoiceSettings'

type Section = {
  id: string
  label: MessageKey
  text: MessageKey
  icon: IconName
  view: ComponentType
}

const GROUPS: Array<{ title: MessageKey; sections: Section[] }> = [
  {
    title: 'settings.group_app',
    sections: [
      {
        id: 'general',
        label: 'settings.general',
        text: 'settings.general_text',
        icon: 'settings',
        view: GeneralSettings,
      },
      {
        id: 'appearance',
        label: 'settings.appearance',
        text: 'settings.appearance_text',
        icon: 'palette',
        view: AppearanceSettings,
      },
      {
        id: 'companion',
        label: 'pet.title',
        text: 'pet.text',
        icon: 'paw',
        view: CompanionSettings,
      },
    ],
  },
  {
    title: 'settings.group_skills',
    sections: [
      {
        id: 'ai',
        label: 'settings.ai',
        text: 'settings.ai_text',
        icon: 'sparkle',
        view: AiSettings,
      },
      {
        id: 'voice',
        label: 'settings.voice',
        text: 'settings.voice_text',
        icon: 'mic',
        view: VoiceSettings,
      },
      {
        id: 'accounts',
        label: 'settings.accounts',
        text: 'accounts.optional',
        icon: 'link',
        view: AccountSettings,
      },
    ],
  },
  {
    title: 'settings.group_data',
    sections: [
      {
        id: 'privacy',
        label: 'settings.privacy',
        text: 'settings.privacy_text',
        icon: 'shield',
        view: PrivacySettings,
      },
      {
        id: 'data',
        label: 'settings.data',
        text: 'settings.data_text',
        icon: 'database',
        view: DataSettings,
      },
      {
        id: 'about',
        label: 'settings.about',
        text: 'settings.about_text',
        icon: 'info',
        view: AboutSettings,
      },
    ],
  },
]
const SECTIONS = GROUPS.flatMap((group) => group.sections)

export function SettingsPage() {
  const sectionId = routeStore.use((route) => route.section)
  const ready = settingsStore.use((state) => state.general !== null)
  const section = SECTIONS.find((item) => item.id === sectionId) ?? SECTIONS[0]
  const View = section.view
  return (
    <div className="settings">
      <nav className="settings-nav" aria-label={t('nav.settings')}>
        {GROUPS.map((group) => (
          <Fragment key={group.title}>
            <h2>{t(group.title)}</h2>
            {group.sections.map((item) => (
              <button
                type="button"
                key={item.id}
                aria-label={t(item.label)}
                data-tip={t(item.label)}
                aria-current={item.id === section.id ? 'page' : undefined}
                onClick={() => navigate(`settings/${item.id}`)}
              >
                <Icon name={item.icon} />
                {t(item.label)}
              </button>
            ))}
          </Fragment>
        ))}
      </nav>
      <section className="page" key={section.id} aria-label={t(section.label)}>
        <header className="page-header">
          <div>
            <h1>{t(section.label)}</h1>
            <p>{t(section.text)}</p>
          </div>
        </header>
        <div className="page-body">
          {ready ? <View /> : <Loading label={t('common.loading')} />}
        </div>
      </section>
    </div>
  )
}
