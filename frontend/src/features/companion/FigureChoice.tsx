import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Icon } from '../../ui/Icon'
import { toast } from '../../ui/feedback'
import { settingsStore, updateDesktop } from '../settings/store'
import { Figure } from './Figure'
import type { FigureKind } from './Figure'

const DRAWN: FigureKind[] = ['logo', 'cat', 'owl', 'robot']

const choosePicture = async () => {
  if ((await window.hooloDesktop?.choosePetPicture()) === false)
    toast('error', t('pet.picture_failed'))
}

export function FigureChoice() {
  const desktop = settingsStore.use((state) => state.desktop)
  if (!desktop) return null
  return (
    <div className="figure-grid" role="radiogroup" aria-label={t('pet.character')}>
      {DRAWN.map((kind) => (
        <button
          type="button"
          role="radio"
          key={kind}
          aria-checked={desktop.petKind === kind}
          onClick={() => void updateDesktop({ petKind: kind })}
        >
          <Figure kind={kind} />
          {t(`figure.${kind}` as MessageKey)}
        </button>
      ))}
      <button
        type="button"
        role="radio"
        aria-checked={desktop.petKind === 'custom'}
        onClick={() => void choosePicture()}
      >
        {desktop.petPicture ? (
          <Figure kind="custom" picture={desktop.petPicture} />
        ) : (
          <span className="figure figure-empty">
            <Icon name="plus" size={24} />
          </span>
        )}
        {t('figure.custom')}
      </button>
    </div>
  )
}
