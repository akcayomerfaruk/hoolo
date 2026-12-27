import { t } from '../../i18n'
import { controlStore, stopControl } from './store'

/** In the title bar while Hoolo clicks and types in another program. */
export function ControlBar() {
  const control = controlStore.use((state) => state.control)
  if (!control) return null
  return (
    <div className="running-bar">
      <span role="status">{t('control.running', { program: control.program })}</span>
      <button type="button" onClick={() => void stopControl()}>
        {t('control.stop')}
      </button>
    </div>
  )
}
