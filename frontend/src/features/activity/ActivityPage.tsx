import { useState } from 'react'

import { formatMoment, t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, Field, IconButton, TextInput } from '../../ui/controls'
import { DateTimeInput } from '../../ui/dates'
import { ConfirmDialog, Dialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import { Badge, Card, EmptyState, Page } from '../../ui/layout'
import { activityStore, cancelJob, createReminder, loadClockAlarms } from './store'

const at = (days: number, hour: number) => {
  const date = new Date()
  date.setDate(date.getDate() + days)
  date.setHours(hour, 0, 0, 0)
  return date
}
/** The next full five minutes, so that the time can be read easily. */
const soon = (minutes: number) =>
  new Date(Math.ceil((Date.now() + minutes * 60_000) / 300_000) * 300_000)

function ReminderDialog({ onClose }: { onClose: () => void }) {
  const [title, setTitle] = useState('')
  const [time, setTime] = useState(() => soon(60))
  const [saving, setSaving] = useState(false)
  const past = time.getTime() <= Date.now()
  const choices: Array<[MessageKey, Date]> = [
    ['activity.in_half_hour', soon(30)],
    ['activity.in_hour', soon(60)],
    ['activity.this_evening', at(0, 20)],
    ['activity.tomorrow_morning', at(1, 9)],
  ]

  const save = async () => {
    setSaving(true)
    const created = await createReminder(title.trim(), time)
    setSaving(false)
    if (created) onClose()
  }

  return (
    <Dialog
      title={t('activity.new_reminder')}
      size="small"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            busy={saving}
            disabled={!title.trim() || past}
            onClick={() => void save()}
          >
            {t('activity.set')}
          </Button>
        </>
      }
    >
      <Field label={t('activity.reminder_text')}>
        {(id) => (
          <TextInput
            id={id}
            value={title}
            maxLength={200}
            onChange={(event) => setTitle(event.target.value)}
            data-autofocus
          />
        )}
      </Field>
      <Field label={t('activity.reminder_time')} error={past ? t('activity.past') : null}>
        {() => (
          <>
            <div className="chips">
              {choices
                .filter(([, date]) => date.getTime() > Date.now())
                .map(([label, date]) => (
                  <button
                    type="button"
                    key={label}
                    aria-pressed={date.getTime() === time.getTime()}
                    onClick={() => setTime(date)}
                  >
                    {t(label)}
                  </button>
                ))}
            </div>
            <DateTimeInput value={time} label={t('activity.reminder_time')} onChange={setTime} />
          </>
        )}
      </Field>
    </Dialog>
  )
}

export function ActivityPage() {
  const { jobs, alarms, alarmsError, alarmsLoading } = activityStore.useFields(
    'jobs',
    'alarms',
    'alarmsError',
    'alarmsLoading',
  )
  const [adding, setAdding] = useState(false)
  const [cancelling, setCancelling] = useState<{ id: string; title: string } | null>(null)

  return (
    <Page
      title={t('nav.activity')}
      description={t('activity.description')}
      actions={
        <Button variant="primary" icon="plus" onClick={() => setAdding(true)}>
          {t('activity.new_reminder')}
        </Button>
      }
    >
      <Card title={t('activity.reminders')}>
        {jobs.length === 0 ? (
          <EmptyState icon="bell" title={t('activity.no_reminders')}>
            {t('activity.no_reminders_text')}
          </EmptyState>
        ) : (
          <ul className="plain-list reminder-list">
            {jobs.map((job) => (
              <li key={job.id}>
                <span className="icon-tile">
                  <Icon name="bell" />
                </span>
                <div>
                  <strong>{job.title}</strong>
                  <span>{formatMoment(job.run_at_utc)}</span>
                </div>
                <IconButton
                  icon="trash"
                  label={t('activity.cancel_named', { title: job.title })}
                  onClick={() => setCancelling(job)}
                />
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card
        title={t('activity.clock')}
        icon="clock"
        description={t('activity.clock_text')}
        actions={
          <Button busy={alarmsLoading} onClick={() => void loadClockAlarms()}>
            {t('activity.clock_read')}
          </Button>
        }
      >
        {alarmsError && (
          <p className="field-error" role="alert">
            {alarmsError}
          </p>
        )}
        {alarms &&
          (alarms.length === 0 ? (
            <p className="hint">{t('activity.no_alarms')}</p>
          ) : (
            <ul className="plain-list">
              {alarms.map((alarm, index) => (
                <li key={`${alarm.label}-${index}`}>
                  <div>
                    <strong>{alarm.time ?? alarm.label}</strong>
                    <span>
                      {[alarm.time && alarm.label, alarm.repeat].filter(Boolean).join(' · ')}
                    </span>
                  </div>
                  <Badge tone={alarm.enabled ? 'success' : 'neutral'}>
                    {t(alarm.enabled ? 'common.on' : 'common.off')}
                  </Badge>
                </li>
              ))}
            </ul>
          ))}
      </Card>

      {adding && <ReminderDialog onClose={() => setAdding(false)} />}
      {cancelling && (
        <ConfirmDialog
          title={t('activity.cancel_question')}
          confirm={t('common.delete')}
          onCancel={() => setCancelling(null)}
          onConfirm={() => {
            void cancelJob(cancelling.id)
            setCancelling(null)
          }}
        >
          <p>{cancelling.title}</p>
        </ConfirmDialog>
      )}
    </Page>
  )
}
