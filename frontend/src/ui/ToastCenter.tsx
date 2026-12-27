import { t } from '../i18n'
import { Button, IconButton } from './controls'
import { dismissToast, toastStore } from './feedback'
import { Icon } from './Icon'

export function ToastCenter() {
  const toasts = toastStore.use((state) => state.toasts)
  return (
    <div className="toasts" role="region" aria-label={t('toast.region')}>
      {toasts.map((item) => (
        <div
          className={`toast toast-${item.kind}`}
          role={item.kind === 'error' ? 'alert' : 'status'}
          key={item.id}
        >
          <Icon
            name={item.kind === 'success' ? 'check' : item.kind === 'error' ? 'warning' : 'info'}
          />
          <p>{item.message}</p>
          {item.action && (
            <Button
              variant="quiet"
              onClick={() => {
                item.action?.run()
                dismissToast(item.id)
              }}
            >
              {item.action.label}
            </Button>
          )}
          <IconButton
            icon="close"
            label={t('common.close')}
            onClick={() => dismissToast(item.id)}
          />
        </div>
      ))}
    </div>
  )
}
