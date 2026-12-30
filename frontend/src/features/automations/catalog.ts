import type { AutomationDraft, BriefingItem, Step, Trigger } from '../../core/types'
import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import type { IconName } from '../../ui/Icon'

export const WEEKDAYS = [0, 1, 2, 3, 4]
export const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]
export const DAY_KEYS: MessageKey[] = [
  'day.mon',
  'day.tue',
  'day.wed',
  'day.thu',
  'day.fri',
  'day.sat',
  'day.sun',
]

export const TRIGGERS: Array<{ kind: Trigger['kind']; label: MessageKey; icon: IconName }> = [
  { kind: 'schedule', label: 'trigger.schedule', icon: 'clock' },
  { kind: 'once', label: 'trigger.once', icon: 'bell' },
  { kind: 'interval', label: 'trigger.interval', icon: 'refresh' },
  { kind: 'startup', label: 'trigger.startup', icon: 'power' },
  { kind: 'battery', label: 'trigger.battery', icon: 'battery' },
  { kind: 'app', label: 'trigger.app', icon: 'app' },
  { kind: 'folder', label: 'trigger.folder', icon: 'folder' },
  { kind: 'alarm', label: 'trigger.alarm', icon: 'bell' },
  { kind: 'manual', label: 'trigger.manual', icon: 'hand' },
]

export const triggerIcon = (kind: Trigger['kind']): IconName =>
  TRIGGERS.find((item) => item.kind === kind)?.icon ?? 'bolt'

const inOneHour = () => new Date(Date.now() + 3_600_000).toISOString()

export const newTrigger = (kind: Trigger['kind']): Trigger => {
  switch (kind) {
    case 'schedule':
      return { kind, time: '09:00', days: WEEKDAYS }
    case 'once':
      return { kind, at: inOneHour() }
    case 'interval':
      return { kind, minutes: 60 }
    case 'battery':
      return { kind, below: 20 }
    case 'app':
      return { kind, name: '' }
    case 'folder':
      return { kind, path: '', extensions: [] }
    default:
      return { kind }
  }
}

export const STEPS: Array<{ kind: Step['kind']; label: MessageKey; icon: IconName }> = [
  { kind: 'open_app', label: 'step.open_app', icon: 'app' },
  { kind: 'open_url', label: 'step.open_url', icon: 'link' },
  { kind: 'briefing', label: 'step.briefing', icon: 'sun' },
  { kind: 'say', label: 'step.say', icon: 'volume' },
  { kind: 'notify', label: 'step.notify', icon: 'bell' },
  { kind: 'ask', label: 'step.ask', icon: 'sparkle' },
  { kind: 'volume', label: 'step.volume', icon: 'volume' },
  { kind: 'brightness', label: 'step.brightness', icon: 'sun' },
  { kind: 'media', label: 'step.media', icon: 'play' },
  { kind: 'layout', label: 'step.layout', icon: 'tiles' },
  { kind: 'windows', label: 'step.windows', icon: 'tiles' },
  { kind: 'tidy', label: 'step.tidy', icon: 'folder' },
  { kind: 'wait', label: 'step.wait', icon: 'clock' },
  { kind: 'power', label: 'step.power', icon: 'power' },
]

export const newStep = (kind: Step['kind']): Step => {
  switch (kind) {
    case 'briefing':
      return { kind, items: ['greeting', 'time', 'weather', 'todos'] }
    case 'say':
    case 'notify':
      return { kind, text: '' }
    case 'open_app':
    case 'layout':
      return { kind, name: '' }
    case 'open_url':
      return { kind, url: '' }
    case 'volume':
      return { kind, level: 30 }
    case 'brightness':
      return { kind, level: 60 }
    case 'media':
      return { kind, action: 'play_pause' }
    case 'windows':
      return { kind, action: 'tile' }
    case 'tidy':
      return { kind, folder: '', by: 'type' }
    case 'power':
      return { kind, action: 'lock' }
    case 'ask':
      return { kind, prompt: '' }
    case 'wait':
      return { kind, seconds: 5 }
  }
}

export const BRIEFING_ITEMS: BriefingItem[] = [
  'greeting',
  'time',
  'weather',
  'todos',
  'calendar',
  'gmail',
  'news',
]

/** The first empty or impossible part, in words; null when everything is filled in. */
export const problemIn = ({ title, trigger, steps }: AutomationDraft): string | null => {
  if (!title.trim()) return t('automations.needs_title')
  if (trigger.kind === 'schedule' && trigger.days.length === 0) return t('automations.needs_day')
  if (trigger.kind === 'once' && !(new Date(trigger.at).getTime() > Date.now()))
    return t('activity.past')
  if (
    (trigger.kind === 'app' && trigger.name.trim().length < 2) ||
    (trigger.kind === 'folder' && !trigger.path.trim())
  )
    return t('automations.needs_trigger')
  if (steps.length === 0) return t('automations.needs_step')
  const empty = steps.find((step) =>
    Object.values(step).some(
      (value) => value === '' || (Array.isArray(value) && value.length === 0),
    ),
  )
  if (empty)
    return t('automations.step_incomplete', {
      step: t(STEPS.find((item) => item.kind === empty.kind)!.label),
    })
  if (steps.slice(0, -1).some((step) => step.kind === 'power' && step.action !== 'lock'))
    return t('automations.power_last')
  return null
}

type Template = {
  icon: IconName
  title: MessageKey
  text: MessageKey
  draft: () => AutomationDraft
}

/** Starting points the user only has to adjust. */
export const TEMPLATES: Template[] = [
  {
    icon: 'sun',
    title: 'template.morning',
    text: 'template.morning_text',
    draft: () => ({
      title: t('template.morning'),
      trigger: { kind: 'schedule', time: '08:30', days: WEEKDAYS },
      steps: [{ kind: 'briefing', items: ['greeting', 'time', 'weather', 'todos'] }],
      enabled: true,
    }),
  },
  {
    icon: 'tiles',
    title: 'template.work',
    text: 'template.work_text',
    draft: () => ({
      title: t('template.work'),
      trigger: { kind: 'manual' },
      steps: [
        { kind: 'open_app', name: '' },
        { kind: 'volume', level: 20 },
        { kind: 'wait', seconds: 5 },
        { kind: 'windows', action: 'tile' },
      ],
      enabled: true,
    }),
  },
  {
    icon: 'moon',
    title: 'template.evening',
    text: 'template.evening_text',
    draft: () => ({
      title: t('template.evening'),
      trigger: { kind: 'schedule', time: '23:30', days: EVERY_DAY },
      steps: [
        { kind: 'media', action: 'stop' },
        { kind: 'power', action: 'sleep' },
      ],
      enabled: true,
    }),
  },
  {
    icon: 'folder',
    title: 'template.downloads',
    text: 'template.downloads_text',
    draft: () => ({
      title: t('template.downloads'),
      trigger: { kind: 'schedule', time: '18:00', days: [4] },
      steps: [{ kind: 'tidy', folder: t('template.downloads_folder'), by: 'type' }],
      enabled: true,
    }),
  },
  {
    icon: 'battery',
    title: 'template.battery',
    text: 'template.battery_text',
    draft: () => ({
      title: t('template.battery'),
      trigger: { kind: 'battery', below: 20 },
      steps: [
        { kind: 'notify', text: t('template.battery_message') },
        { kind: 'brightness', level: 30 },
      ],
      enabled: true,
    }),
  },
]

/** A step has no name of its own; the key follows it when it is moved. */
export type KeyedStep = { key: string; step: Step }

export const withKey = (step: Step): KeyedStep => ({ key: crypto.randomUUID(), step })
