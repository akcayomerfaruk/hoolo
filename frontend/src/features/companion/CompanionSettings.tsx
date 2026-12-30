import { useEffect } from 'react'

import { t } from '../../i18n'
import { Button, Segmented, Switch } from '../../ui/controls'
import { Card, Row } from '../../ui/layout'
import { ShortcutButton } from '../settings/ShortcutButton'
import { settingsStore, updateDesktop } from '../settings/store'
import { CallCard } from './CallCard'
import { earStore } from './companion'
import { Figure } from './Figure'
import { FigureChoice } from './FigureChoice'

/** Shows live whether a snap is heard, without starting a conversation. */
function SnapTest() {
  const { open, failed, cracks, snaps } = earStore.useFields('open', 'failed', 'cracks', 'snaps')
  useEffect(() => earStore.set({ cracks: 0, snaps: 0 }), [])
  return (
    <div className="snap-test" role="status">
      <Figure kind="logo" mood={snaps > 0 ? 'happy' : open ? 'listening' : 'idle'} />
      <p>
        {failed
          ? t('live.no_microphone')
          : snaps > 0
            ? t('snap.heard', { count: snaps })
            : cracks > 0
              ? t('snap.almost', { count: cracks })
              : t('snap.try')}
      </p>
    </div>
  )
}

export function CompanionSettings() {
  const desktop = settingsStore.use((state) => state.desktop)
  // Here snaps and calls are tried out; they must not start a conversation.
  useEffect(() => {
    earStore.set({ testing: true, calls: 0 })
    return () => earStore.set({ testing: false })
  }, [])
  if (!desktop) return <p className="hint">{t('pet.only_desktop')}</p>
  return (
    <>
      <Card
        title={t('pet.show')}
        description={t('pet.show_text')}
        actions={
          <Switch
            checked={desktop.petEnabled}
            label={t('pet.show')}
            onChange={(petEnabled) => void updateDesktop({ petEnabled })}
          />
        }
      >
        {desktop.petEnabled && (
          <>
            <FigureChoice />
            <Row title={t('pet.size')}>
              <Segmented
                value={desktop.petSize}
                label={t('pet.size')}
                onChange={(petSize) => void updateDesktop({ petSize })}
                options={[
                  { value: 'small', label: t('pet.small') },
                  { value: 'medium', label: t('pet.medium') },
                  { value: 'large', label: t('pet.large') },
                ]}
              />
            </Row>
            <Row title={t('pet.full_screen')} description={t('pet.full_screen_text')}>
              <Switch
                checked={desktop.petHideFullScreen}
                label={t('pet.full_screen')}
                onChange={(petHideFullScreen) => void updateDesktop({ petHideFullScreen })}
              />
            </Row>
            <Row title={t('pet.shortcut')} description={t('pet.shortcut_text')}>
              <ShortcutButton
                value={desktop.petShortcut}
                label={t('pet.shortcut')}
                onChange={(petShortcut) => void updateDesktop({ petShortcut })}
              />
            </Row>
            <Row title={t('pet.words')} description={t('pet.words_text')}>
              <Switch
                checked={desktop.petWords}
                label={t('pet.words')}
                onChange={(petWords) => void updateDesktop({ petWords })}
              />
            </Row>
            <Row title={t('writing.shortcut')} description={t('writing.shortcut_text')}>
              {desktop.textEnabled && (
                <ShortcutButton
                  value={desktop.textShortcut}
                  label={t('writing.shortcut')}
                  onChange={(textShortcut) => void updateDesktop({ textShortcut })}
                />
              )}
              <Switch
                checked={desktop.textEnabled}
                label={t('writing.shortcut')}
                onChange={(textEnabled) => void updateDesktop({ textEnabled })}
              />
            </Row>
            <Row title={t('pet.see')} description={t('pet.see_text')}>
              <Button
                icon="minimize"
                onClick={() => window.hooloDesktop?.windowControl('minimize')}
              >
                {t('pet.see_now')}
              </Button>
            </Row>
          </>
        )}
      </Card>
      <Card title={t('snap.title')} description={t('snap.text')}>
        <Row title={t('snap.gesture')}>
          <Segmented
            value={desktop.snap}
            label={t('snap.gesture')}
            onChange={(snap) => void updateDesktop({ snap })}
            options={[
              { value: 'off', label: t('common.off') },
              { value: 'double', label: t('snap.double') },
              { value: 'single', label: t('snap.single') },
            ]}
          />
        </Row>
        {desktop.snap !== 'off' && (
          <>
            <Row title={t('snap.sensitivity')} description={t('snap.sensitivity_text')}>
              <Segmented
                value={desktop.snapSensitivity}
                label={t('snap.sensitivity')}
                onChange={(snapSensitivity) => void updateDesktop({ snapSensitivity })}
                options={[
                  { value: 'low', label: t('snap.low') },
                  { value: 'medium', label: t('snap.medium') },
                  { value: 'high', label: t('snap.high') },
                ]}
              />
            </Row>
            <SnapTest key={`${desktop.snap}-${desktop.snapSensitivity}`} />
          </>
        )}
      </Card>
      <CallCard />
    </>
  )
}
