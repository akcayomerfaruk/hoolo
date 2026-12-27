import { client } from './core/client'
import { Figure } from './features/companion/Figure'
import { ControlBar } from './features/control/ControlBar'
import { RecordingBar } from './features/recording/RecordingBar'
import { t } from './i18n'
import { Icon } from './ui/Icon'

export function TitleBar() {
  const status = client.status.use((state) => state.value)
  const control = (action: 'minimize' | 'maximize' | 'close') => () =>
    window.hooloDesktop?.windowControl(action)
  return (
    <header className="titlebar">
      <span className="brand">
        <Figure kind="logo" />
        Hoolo
      </span>
      {status !== 'online' && (
        <span className="connection" role="status">
          {status !== 'rejected' && <span className="spinner" aria-hidden="true" />}
          {t(
            status === 'rejected'
              ? 'connection.rejected'
              : status === 'offline'
                ? 'connection.offline'
                : 'connection.connecting',
          )}
        </span>
      )}
      <RecordingBar />
      <ControlBar />
      <div className="window-controls">
        <button type="button" aria-label={t('window.minimize')} onClick={control('minimize')}>
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M3.5 8.5h9" />
          </svg>
        </button>
        <button type="button" aria-label={t('window.maximize')} onClick={control('maximize')}>
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <rect x="3.8" y="3.8" width="8.4" height="8.4" rx="1" />
          </svg>
        </button>
        <button
          type="button"
          className="window-close"
          aria-label={t('window.close')}
          onClick={control('close')}
        >
          <Icon name="close" size={15} />
        </button>
      </div>
    </header>
  )
}
