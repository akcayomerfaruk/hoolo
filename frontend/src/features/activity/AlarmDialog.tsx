import { formatTime, t } from '../../i18n'
import { Button } from '../../ui/controls'
import { Dialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import { settingsStore } from '../settings/store'
import { activityStore, answerAlarm } from './store'

export function AlarmDialog() {
  const alarm = activityStore.use((state) => state.ringing)
  const minutes = settingsStore.use((state) => state.providers?.alarm.snooze_minutes ?? 10)
  if (!alarm) return null
  return (
    <Dialog
      title={t('activity.alarm')}
      size="small"
      role="alertdialog"
      footer={
        <>
          <Button onClick={() => void answerAlarm('snooze', minutes)}>
            {t('activity.snooze', { minutes })}
          </Button>
          <Button
            variant="primary"
            onClick={() => void answerAlarm('dismiss', minutes)}
            data-autofocus
          >
            {t('activity.dismiss')}
          </Button>
        </>
      }
    >
      <div className="alarm-face">
        <span className="icon-tile">
          <Icon name="bell" size={28} />
        </span>
        <p className="alarm-time">{formatTime(alarm.run_at_utc)}</p>
        <p>{alarm.title}</p>
      </div>
    </Dialog>
  )
}
