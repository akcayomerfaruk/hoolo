import { DEFAULT_SHORTCUTS, setShortcuts, shortcutStore } from '../../core/shortcuts'
import type { ShortcutAction } from '../../core/shortcuts'
import type { GeneralSettings as GeneralValues, Language } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, Segmented, Switch } from '../../ui/controls'
import { Card, Row } from '../../ui/layout'
import { PlaceRows } from '../places/PlaceChoice'
import { ShortcutButton } from './ShortcutButton'
import { settingsStore, updateDesktop, updateGeneral } from './store'

type Style = GeneralValues['speaking_style']
const STYLE_TEXTS: Record<Style, MessageKey> = {
  friendly: 'general.style_friendly_text',
  formal: 'general.style_formal_text',
  playful: 'general.style_playful_text',
}

export function GeneralSettings() {
  const { desktop, general } = settingsStore.useFields('desktop', 'general')
  return (
    <>
      <Card title={t('general.you')}>
        <Row title={t('general.language')}>
          <Segmented<Language>
            value={general?.language ?? 'tr'}
            label={t('general.language')}
            onChange={(language) => void updateGeneral({ language })}
            options={[
              { value: 'tr', label: 'Türkçe' },
              { value: 'en', label: 'English' },
            ]}
          />
        </Row>
        <Row
          title={t('general.style')}
          description={t(STYLE_TEXTS[general?.speaking_style ?? 'friendly'])}
        >
          <Segmented<Style>
            value={general?.speaking_style ?? 'friendly'}
            label={t('general.style')}
            onChange={(speaking_style) => void updateGeneral({ speaking_style })}
            options={[
              { value: 'friendly', label: t('general.style_friendly') },
              { value: 'formal', label: t('general.style_formal') },
              { value: 'playful', label: t('general.style_playful') },
            ]}
          />
        </Row>
        <PlaceRows />
      </Card>
      {desktop && (
        <Card title={t('general.window')}>
          <Row title={t('general.background')} description={t('general.background_text')}>
            <Switch
              checked={desktop.background}
              label={t('general.background')}
              onChange={(background) =>
                void updateDesktop(
                  background ? { background } : { background, launchAtLogin: false },
                )
              }
            />
          </Row>
          <Row title={t('general.login')} description={t('general.login_text')}>
            <Switch
              checked={desktop.launchAtLogin}
              label={t('general.login')}
              onChange={(launchAtLogin) =>
                void updateDesktop(
                  launchAtLogin ? { launchAtLogin, background: true } : { launchAtLogin },
                )
              }
            />
          </Row>
          <Row title={t('general.quick')} description={t('general.quick_text')}>
            {desktop.quickEnabled && (
              <ShortcutButton
                value={desktop.quickShortcut}
                label={t('general.quick')}
                onChange={(quickShortcut) => void updateDesktop({ quickShortcut })}
              />
            )}
            <Switch
              checked={desktop.quickEnabled}
              label={t('general.quick')}
              onChange={(quickEnabled) => void updateDesktop({ quickEnabled })}
            />
          </Row>
          <Row title={t('general.update_check')} description={t('general.update_check_text')}>
            <Switch
              checked={general?.update_check_enabled ?? false}
              label={t('general.update_check')}
              onChange={(value) => void updateGeneral({ update_check_enabled: value })}
            />
          </Row>
        </Card>
      )}
      <Shortcuts />
    </>
  )
}

function Shortcuts() {
  const shortcuts = shortcutStore.use((state) => state.shortcuts)
  const change = (action: ShortcutAction, shortcut: string) => {
    // One key combination does one thing: the other action takes the old keys.
    const other = (Object.keys(shortcuts) as ShortcutAction[]).find(
      (item) => item !== action && shortcuts[item] === shortcut,
    )
    setShortcuts({
      ...shortcuts,
      ...(other ? { [other]: shortcuts[action] } : {}),
      [action]: shortcut,
    })
  }
  return (
    <Card
      title={t('shortcuts.title')}
      description={t('shortcuts.text')}
      actions={
        <Button variant="quiet" onClick={() => setShortcuts(DEFAULT_SHORTCUTS)}>
          {t('shortcuts.reset')}
        </Button>
      }
    >
      {(Object.keys(DEFAULT_SHORTCUTS) as ShortcutAction[]).map((action) => {
        const label = t(`shortcuts.${action}` as MessageKey)
        return (
          <Row title={label} key={action}>
            <ShortcutButton
              value={shortcuts[action]}
              label={label}
              onChange={(shortcut) => change(action, shortcut)}
            />
          </Row>
        )
      })}
    </Card>
  )
}
