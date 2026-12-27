import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { OptionCard } from '../../ui/controls'
import type { IconName } from '../../ui/Icon'
import { Badge, Loading } from '../../ui/layout'
import type { useProvider } from './useProvider'

type About = { icon: IconName; title: MessageKey; text: MessageKey; tags: MessageKey[] }

const ABOUT: Partial<Record<string, About>> = {
  gemini_flash: {
    icon: 'sparkle',
    title: 'ai.gemini',
    text: 'ai.gemini_about',
    tags: ['ai.recommended', 'ai.free'],
  },
  ollama: { icon: 'home', title: 'ai.ollama', text: 'ai.ollama_about', tags: ['ai.offline'] },
  gemini: {
    icon: 'sparkle',
    title: 'ai.gemini',
    text: 'voice.gemini_about',
    tags: ['voice.most_accurate'],
  },
  vosk: { icon: 'home', title: 'voice.offline', text: 'voice.offline_about', tags: ['ai.offline'] },
}

export function ProviderChoice({
  label,
  options,
  shown,
  pick,
}: { label: string } & ReturnType<typeof useProvider>) {
  if (options.length === 0) return <Loading label={t('common.loading')} />
  return (
    <div className="option-grid" role="radiogroup" aria-label={label}>
      {options.map((option) => {
        const about = ABOUT[option.id]
        const ready = option.status === 'ready'
        return (
          <OptionCard
            key={option.id}
            icon={about?.icon ?? 'volume'}
            title={about ? t(about.title) : option.label}
            text={about ? t(about.text) : option.description}
            checked={option.id === shown?.id}
            onSelect={() => pick(option.id)}
            tags={
              ready ? (
                <Badge tone="success">
                  {t(option.selected ? 'provider.in_use' : 'provider.ready')}
                </Badge>
              ) : (
                about?.tags.map((tag) => (
                  <Badge key={tag} tone={tag === 'ai.recommended' ? 'accent' : 'neutral'}>
                    {t(tag)}
                  </Badge>
                ))
              )
            }
          />
        )
      })}
    </div>
  )
}
