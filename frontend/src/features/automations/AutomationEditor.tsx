import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'

import { client } from '../../core/client'
import type { AutomationDraft, BriefingItem, Step, Trigger } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import {
  Button,
  Field,
  IconButton,
  NumberInput,
  Segmented,
  Select,
  Slider,
  TagInput,
  TextInput,
} from '../../ui/controls'
import { DateTimeInput, TimeInput } from '../../ui/dates'
import { Dialog } from '../../ui/Dialog'
import { errorText } from '../../ui/feedback'
import { Icon } from '../../ui/Icon'
import { MenuItems, Popover } from '../../ui/Popover'
import { AppInput } from '../computer/AppInput'
import { computerStore, loadComputer } from '../computer/store'
import {
  BRIEFING_ITEMS,
  DAY_KEYS,
  EVERY_DAY,
  newStep,
  newTrigger,
  problemIn,
  STEPS,
  TRIGGERS,
  WEEKDAYS,
} from './catalog'
import { saveAutomation } from './store'

type Keyed = { key: string; step: Step }
type Change<T> = (value: T) => void

const MAX_STEPS = 12
const withKey = (step: Step): Keyed => ({ key: crypto.randomUUID(), step })
function FolderInput({ value, onChange }: { value: string; onChange: Change<string> }) {
  const choose = async () => {
    const path = await window.hooloDesktop?.chooseFolder()
    if (path) onChange(path)
  }
  return (
    <div className="input-with-action">
      <TextInput
        value={value}
        placeholder={t('automations.folder')}
        aria-label={t('automations.folder')}
        onChange={(event) => onChange(event.target.value)}
      />
      <button type="button" onClick={() => void choose()}>
        {t('common.choose')}
      </button>
    </div>
  )
}

function TriggerForm({ trigger, onChange }: { trigger: Trigger; onChange: Change<Trigger> }) {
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

function Options<T extends string>({
  value,
  options,
  label,
  onChange,
}: {
  value: T
  options: Record<T, MessageKey>
  label: string
  onChange: Change<T>
}) {
  const choices = (Object.entries(options) as Array<[T, MessageKey]>).map(([option, key]) => ({
    value: option,
    label: t(key),
  }))
  return <Segmented value={value} options={choices} label={label} onChange={onChange} />
}

function StepForm({ step, onChange }: { step: Step; onChange: Change<Step> }): ReactNode {
  const layouts = computerStore.use((state) => state.status?.layouts)
  const label = t(STEPS.find((item) => item.kind === step.kind)!.label)
  switch (step.kind) {
    case 'briefing': {
      const toggle = (item: BriefingItem) =>
        onChange({
          ...step,
          items: step.items.includes(item)
            ? step.items.filter((known) => known !== item)
            : [...step.items, item],
        })
      return (
        <div className="chips" role="group" aria-label={label}>
          {BRIEFING_ITEMS.map((item) => (
            <button
              type="button"
              key={item}
              aria-pressed={step.items.includes(item)}
              onClick={() => toggle(item)}
            >
              {t(`briefing.${item}` as MessageKey)}
            </button>
          ))}
        </div>
      )
    }
    case 'say':
      return (
        <TextInput
          value={step.text}
          maxLength={500}
          placeholder={t('step.say_hint')}
          aria-label={label}
          onChange={(event) => onChange({ ...step, text: event.target.value })}
        />
      )
    case 'notify':
      return (
        <TextInput
          value={step.text}
          maxLength={200}
          placeholder={t('step.notify_hint')}
          aria-label={label}
          onChange={(event) => onChange({ ...step, text: event.target.value })}
        />
      )
    case 'open_app':
      return <AppInput value={step.name} onChange={(name) => onChange({ ...step, name })} />
    case 'open_url':
      return (
        <TextInput
          value={step.url}
          placeholder="https://"
          aria-label={label}
          onChange={(event) => onChange({ ...step, url: event.target.value })}
        />
      )
    case 'volume':
      return (
        <Slider
          value={step.level}
          label={label}
          onCommit={(level) => onChange({ ...step, level })}
        />
      )
    case 'brightness':
      return (
        <Slider
          value={step.level}
          min={5}
          label={label}
          onCommit={(level) => onChange({ ...step, level })}
        />
      )
    case 'media':
      return (
        <Options
          value={step.action}
          label={label}
          options={{
            play_pause: 'media.play_pause',
            next: 'media.next',
            previous: 'media.previous',
            stop: 'media.stop',
          }}
          onChange={(action) => onChange({ ...step, action })}
        />
      )
    case 'layout':
      return layouts?.length ? (
        <Select
          value={step.name}
          aria-label={label}
          onChange={(event) => onChange({ ...step, name: event.target.value })}
        >
          <option value="">{t('step.choose_layout')}</option>
          {layouts.map((layout) => (
            <option key={layout.name}>{layout.name}</option>
          ))}
        </Select>
      ) : (
        <p className="hint">{t('step.no_layouts')}</p>
      )
    case 'windows':
      return (
        <Options
          value={step.action}
          label={label}
          options={{ tile: 'computer.tile', minimize_all: 'computer.minimize_all' }}
          onChange={(action) => onChange({ ...step, action })}
        />
      )
    case 'tidy':
      return (
        <>
          <FolderInput value={step.folder} onChange={(folder) => onChange({ ...step, folder })} />
          <Options
            value={step.by}
            label={t('step.tidy_by')}
            options={{ type: 'step.by_type', month: 'step.by_month' }}
            onChange={(by) => onChange({ ...step, by })}
          />
        </>
      )
    case 'power':
      return (
        <Options
          value={step.action}
          label={label}
          options={{
            lock: 'power.lock',
            sleep: 'power.sleep',
            shutdown: 'power.shutdown',
            restart: 'power.restart',
          }}
          onChange={(action) => onChange({ ...step, action })}
        />
      )
    case 'ask':
      return (
        <TextInput
          value={step.prompt}
          maxLength={2000}
          placeholder={t('step.ask_hint')}
          aria-label={label}
          onChange={(event) => onChange({ ...step, prompt: event.target.value })}
        />
      )
    case 'wait':
      return (
        <NumberInput
          value={step.seconds}
          min={1}
          max={600}
          unit={t('unit.seconds')}
          label={label}
          onChange={(seconds) => onChange({ ...step, seconds })}
        />
      )
  }
}

export function AutomationEditor({
  initial,
  id,
  onClose,
}: {
  initial: AutomationDraft
  id?: string
  onClose: () => void
}) {
  const [title, setTitle] = useState(initial.title)
  const [trigger, setTrigger] = useState(initial.trigger)
  const [items, setItems] = useState(() => initial.steps.map(withKey))
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => client.whenOnline(() => void loadComputer()), [])

  const move = (index: number, by: number) =>
    setItems((current) => {
      const next = [...current]
      const [item] = next.splice(index, 1)
      next.splice(index + by, 0, item)
      return next
    })

  const save = async () => {
    const draft: AutomationDraft = {
      title: title.trim(),
      trigger,
      steps: items.map((item) => item.step),
      enabled: initial.enabled,
    }
    const problem = problemIn(draft)
    setError(problem)
    if (problem) return
    setSaving(true)
    try {
      await saveAutomation(draft, id)
      onClose()
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setSaving(false)
    }
  }

  const unattended = items.some(({ step }) => step.kind === 'power' || step.kind === 'tidy')

  return (
    <Dialog
      title={t(id ? 'automations.edit' : 'automations.new')}
      size="large"
      onClose={onClose}
      footer={
        <>
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" busy={saving} onClick={() => void save()}>
            {t('common.save')}
          </Button>
        </>
      }
    >
      <Field label={t('automations.name')}>
        {(fieldId) => (
          <TextInput
            id={fieldId}
            value={title}
            maxLength={80}
            data-autofocus
            onChange={(event) => setTitle(event.target.value)}
          />
        )}
      </Field>

      <h3>{t('automations.when')}</h3>
      <div className="choice-grid" role="group" aria-label={t('automations.when')}>
        {TRIGGERS.map((option) => (
          <button
            type="button"
            key={option.kind}
            aria-pressed={trigger.kind === option.kind}
            onClick={() => option.kind !== trigger.kind && setTrigger(newTrigger(option.kind))}
          >
            <Icon name={option.icon} />
            {t(option.label)}
          </button>
        ))}
      </div>
      <div className="trigger-form">
        <TriggerForm trigger={trigger} onChange={setTrigger} />
      </div>

      <h3>{t('automations.what')}</h3>
      <ol className="step-list">
        {items.map(({ key, step }, index) => {
          const about = STEPS.find((item) => item.kind === step.kind)!
          return (
            <li key={key}>
              <span className="icon-tile">
                <Icon name={about.icon} />
              </span>
              <strong>{t(about.label)}</strong>
              <span className="step-actions">
                <IconButton
                  icon="up"
                  label={t('automations.move_up')}
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                />
                <IconButton
                  icon="down"
                  label={t('automations.move_down')}
                  disabled={index === items.length - 1}
                  onClick={() => move(index, 1)}
                />
                <IconButton
                  icon="trash"
                  label={t('automations.remove_step')}
                  onClick={() => setItems((current) => current.filter((item) => item.key !== key))}
                />
              </span>
              <div className="step-form">
                <StepForm
                  step={step}
                  onChange={(value) =>
                    setItems((current) =>
                      current.map((item) => (item.key === key ? { key, step: value } : item)),
                    )
                  }
                />
              </div>
            </li>
          )
        })}
      </ol>
      {items.length < MAX_STEPS && (
        <Popover
          label={t('automations.add_step')}
          role="menu"
          className="step-menu"
          trigger={(props) => (
            <Button className="add-step" icon="plus" aria-haspopup="menu" {...props}>
              {t('automations.add_step')}
            </Button>
          )}
        >
          {(close) => (
            <MenuItems
              close={close}
              items={STEPS.map((option) => ({
                label: t(option.label),
                icon: option.icon,
                run: () => setItems((current) => [...current, withKey(newStep(option.kind))]),
              }))}
            />
          )}
        </Popover>
      )}
      {unattended && (
        <p className="notice notice-warning">
          <Icon name="warning" />
          {t('automations.unattended')}
        </p>
      )}
    </Dialog>
  )
}
