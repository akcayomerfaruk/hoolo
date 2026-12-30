import type { ReactNode } from 'react'

import type { BriefingItem, Step } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { NumberInput, Select, Slider, TextInput } from '../../ui/controls'
import { AppInput } from '../computer/AppInput'
import { computerStore } from '../computer/store'
import { BRIEFING_ITEMS, STEPS } from './catalog'
import { FolderInput, Options } from './fields'

function BriefingItems({
  chosen,
  label,
  onChange,
}: {
  chosen: BriefingItem[]
  label: string
  onChange: (items: BriefingItem[]) => void
}) {
  const toggle = (item: BriefingItem) =>
    onChange(chosen.includes(item) ? chosen.filter((known) => known !== item) : [...chosen, item])
  return (
    <div className="chips" role="group" aria-label={label}>
      {BRIEFING_ITEMS.map((item) => (
        <button
          type="button"
          key={item}
          aria-pressed={chosen.includes(item)}
          onClick={() => toggle(item)}
        >
          {t(`briefing.${item}` as MessageKey)}
        </button>
      ))}
    </div>
  )
}

/** One of the window layouts the user saved on the computer page. */
function LayoutInput({
  value,
  label,
  onChange,
}: {
  value: string
  label: string
  onChange: (name: string) => void
}) {
  const layouts = computerStore.use((state) => state.status?.layouts)
  if (!layouts?.length) return <p className="hint">{t('step.no_layouts')}</p>
  return (
    <Select value={value} aria-label={label} onChange={(event) => onChange(event.target.value)}>
      <option value="">{t('step.choose_layout')}</option>
      {layouts.map((layout) => (
        <option key={layout.name}>{layout.name}</option>
      ))}
    </Select>
  )
}

/** What one step needs to know. */
export function StepForm({
  step,
  onChange,
}: {
  step: Step
  onChange: (step: Step) => void
}): ReactNode {
  const label = t(STEPS.find((item) => item.kind === step.kind)!.label)
  const text = (
    value: string,
    placeholder: string,
    change: (value: string) => Step,
    maxLength?: number,
  ) => (
    <TextInput
      value={value}
      maxLength={maxLength}
      placeholder={placeholder}
      aria-label={label}
      onChange={(event) => onChange(change(event.target.value))}
    />
  )
  switch (step.kind) {
    case 'briefing':
      return (
        <BriefingItems
          chosen={step.items}
          label={label}
          onChange={(items) => onChange({ ...step, items })}
        />
      )
    case 'say':
      return text(step.text, t('step.say_hint'), (value) => ({ ...step, text: value }), 500)
    case 'notify':
      return text(step.text, t('step.notify_hint'), (value) => ({ ...step, text: value }), 200)
    case 'ask':
      return text(step.prompt, t('step.ask_hint'), (prompt) => ({ ...step, prompt }), 2000)
    case 'open_url':
      return text(step.url, 'https://', (url) => ({ ...step, url }))
    case 'volume':
    case 'brightness':
      return (
        <Slider
          value={step.level}
          min={step.kind === 'brightness' ? 5 : 0}
          label={label}
          onCommit={(level) => onChange({ ...step, level })}
        />
      )
    case 'layout':
      return (
        <LayoutInput
          value={step.name}
          label={label}
          onChange={(name) => onChange({ ...step, name })}
        />
      )
    case 'open_app':
      return <AppInput value={step.name} onChange={(name) => onChange({ ...step, name })} />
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
