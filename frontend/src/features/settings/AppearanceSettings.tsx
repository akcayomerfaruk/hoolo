import { changeTheme, THEMES, themeStore } from '../../core/theme'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Card } from '../../ui/layout'
import { FigureChoice } from '../companion/FigureChoice'

export function ThemeChoice() {
  const selected = themeStore.use((state) => state.theme)
  return (
    <div className="theme-grid" role="radiogroup" aria-label={t('appearance.theme')}>
      {THEMES.map(({ id, swatches: [background, , accent, light] }) => (
        <button
          type="button"
          role="radio"
          key={id}
          aria-checked={selected === id}
          onClick={() => changeTheme(id)}
        >
          <span className="theme-sample" aria-hidden="true" style={{ background }}>
            <i />
            <span>
              <b style={{ background: light }} />
              <b style={{ background: light }} />
              <b style={{ background: accent }} />
            </span>
          </span>
          <strong>{t(`theme.${id}` as MessageKey)}</strong>
        </button>
      ))}
    </div>
  )
}

export function AppearanceSettings() {
  return (
    <>
      <Card title={t('appearance.theme')} description={t('appearance.text')}>
        <ThemeChoice />
      </Card>
      <Card title={t('pet.character')} description={t('pet.character_text')}>
        <FigureChoice />
      </Card>
    </>
  )
}
