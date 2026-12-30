import type { Trigger } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, NumberInput, Slider, TagInput } from '../../ui/controls'
import { DateTimeInput, TimeInput } from '../../ui/dates'
import { AppInput } from '../computer/AppInput'
import { DAY_KEYS, EVERY_DAY, WEEKDAYS } from './catalog'
import { FolderInput } from './fields'

/** When an automation starts. */
export function TriggerForm({
  trigger,
  onChange,
}: {
  trigger: Trigger
  onChange: (trigger: Trigger) => void
}) {
  switch (trigger.kind) {
    case 'schedule': {
      const toggle = (day: number) =>
        onChange({
          ...trigger,
          days: trigger.days.includes(day)
            ? trigger.days.filter((item) => item !== day)
            : [...trigger.days, day].sort(),
        })
      return (
        <>
          <TimeInput
            value={trigger.time}
            label={t('automations.time')}
            onChange={(time) => onChange({ ...trigger, time })}
          />
          <div className="days" role="group" aria-label={t('automations.days')}>
            {DAY_KEYS.map((key, day) => (
              <button
                type="button"
                key={key}
                aria-pressed={trigger.days.includes(day)}
                onClick={() => toggle(day)}
              >
                {t(key)}
              </button>
            ))}
          </div>
          <div className="button-row">
            <Button variant="quiet" onClick={() => onChange({ ...trigger, days: WEEKDAYS })}>
              {t('automations.weekdays')}
            </Button>
            <Button variant="quiet" onClick={() => onChange({ ...trigger, days: EVERY_DAY })}>
              {t('automations.every_day')}
            </Button>
          </div>
        </>
      )
    }
    case 'once':
      return (
        <DateTimeInput
          value={new Date(trigger.at)}
          label={t('automations.time')}
          onChange={(at) => onChange({ ...trigger, at: at.toISOString() })}
        />
      )
    case 'interval':
      return (
        <>
          <NumberInput
            value={trigger.minutes}
            min={5}
            max={1440}
            step={5}
            unit={t('unit.minutes')}
            label={t('trigger.interval')}
            onChange={(minutes) => onChange({ ...trigger, minutes })}
          />
          <span className="hint">{t('trigger.interval_text')}</span>
        </>
      )
    case 'battery':
      return (
        <Slider
          value={trigger.below}
          min={5}
          label={t('trigger.battery')}
          icon="battery"
          onCommit={(below) => onChange({ ...trigger, below: Math.min(95, below) })}
        />
      )
    case 'app':
      return <AppInput value={trigger.name} onChange={(name) => onChange({ ...trigger, name })} />
    case 'folder':
      return (
        <>
          <FolderInput value={trigger.path} onChange={(path) => onChange({ ...trigger, path })} />
          <TagInput
            values={trigger.extensions}
            label={t('automations.extensions')}
            placeholder={t('automations.extensions')}
            onChange={(extensions) => onChange({ ...trigger, extensions })}
          />
        </>
      )
    default:
      return <p className="hint">{t(`trigger.${trigger.kind}_text` as MessageKey)}</p>
  }
}
