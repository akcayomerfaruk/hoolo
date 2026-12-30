import { useState } from 'react'

import type { Language, Voice } from '../../core/types'
import { currentLanguage, formatPercent, languageName, t } from '../../i18n'
import { Button, IconButton, Segmented, Select, Switch } from '../../ui/controls'
import { Card, Disclosure, Meter, Row } from '../../ui/layout'
import { ProviderChoice } from './ProviderChoice'
import {
  cancelModelDownload,
  deleteModel,
  downloadModel,
  previewVoice,
  saveAlarmPreferences,
  saveLiveModel,
  settingsStore,
  setVoiceReply,
  updateGeneral,
} from './store'
import { useProvider } from './useProvider'

const LANGUAGE_NAMES: Record<Language, 'language.tr' | 'language.en'> = {
  tr: 'language.tr',
  en: 'language.en',
}

export function SpeechModels() {
  const { models, downloads } = settingsStore.useFields('models', 'downloads')
  return (
    <>
      {models.map((model) => {
        const percent = downloads[model.language]
        return (
          <Row
            key={model.language}
            title={t(LANGUAGE_NAMES[model.language])}
            description={t(model.installed ? 'voice.model_installed' : 'voice.model_size', {
              size: model.size_mb,
            })}
          >
            {percent !== undefined ? (
              <>
                <Meter value={percent} label={t('voice.downloading')} />
                <span>{formatPercent(percent)}</span>
                <Button onClick={() => cancelModelDownload(model.language)}>
                  {t('common.cancel')}
                </Button>
              </>
            ) : model.installed ? (
              <Button variant="quiet" icon="trash" onClick={() => void deleteModel(model.language)}>
                {t('common.delete')}
              </Button>
            ) : (
              <Button icon="download" onClick={() => downloadModel(model.language)}>
                {t('voice.download')}
              </Button>
            )}
          </Row>
        )
      })}
    </>
  )
}

/** "Microsoft Tolga Desktop" is Tolga. */
const personName = (voice: Voice) =>
  voice.name.replace(/^Microsoft\s+/, '').replace(/\s+Desktop$/, '')

const regionName = (code: string) => {
  try {
    const region = new Intl.Locale(code).region
    return region
      ? (new Intl.DisplayNames([currentLanguage()], { type: 'region' }).of(region) ?? '')
      : ''
  } catch {
    return ''
  }
}

/** Voices by language, the user's own first; every one can be heard before it is chosen. */
const byLanguage = (voices: Voice[]) => {
  const groups = new Map<string, Voice[]>()
  for (const voice of voices) {
    const language = voice.language.split('-')[0]
    groups.set(language, [...(groups.get(language) ?? []), voice])
  }
  return [...groups].sort(
    ([a], [b]) =>
      Number(b === currentLanguage()) - Number(a === currentLanguage()) || a.localeCompare(b),
  )
}

export function VoiceList() {
  const { voices, general } = settingsStore.useFields('voices', 'general')
  const [playing, setPlaying] = useState<string | null>(null)
  const chosen = general?.windows_voice ?? ''

  const preview = async (id: string) => {
    setPlaying(id)
    await previewVoice(id)
    setPlaying(null)
  }
  const option = (id: string, name: string, about: string) => (
    <div key={id}>
      <button
        type="button"
        role="radio"
        aria-checked={chosen === id}
        onClick={() => chosen !== id && void updateGeneral({ windows_voice: id })}
      >
        <span className="radio-mark" aria-hidden="true" />
        <span>
          <strong>{name}</strong>
          <small>{about}</small>
        </span>
      </button>
      {playing === id ? (
        <span className="spinner" role="status" aria-label={t('voice.playing')} />
      ) : (
        <IconButton
          icon="play"
          label={t('voice.listen_named', { name })}
          disabled={playing !== null}
          onClick={() => void preview(id)}
        />
      )}
    </div>
  )

  return (
    <div className="voice-list" role="radiogroup" aria-label={t('voice.output')}>
      {option('', t('voice.automatic'), t('voice.automatic_text'))}
      {byLanguage(voices).flatMap(([language, items]) => [
        <h3 key={language}>{languageName(language)}</h3>,
        ...items.map((voice) => option(voice.id, personName(voice), regionName(voice.language))),
      ])}
    </div>
  )
}

export function VoiceSettings() {
  const { providers, voiceReply } = settingsStore.useFields('providers', 'voiceReply')
  const speech = useProvider('tts')
  const hearing = useProvider('stt')
  const liveModels = providers?.gemini_live_models
  const alarm = providers?.alarm
  return (
    <>
      <Card title={t('voice.output')} description={t('voice.windows_voice_text')}>
        <Row title={t('voice.reply')} description={t('voice.reply_text')}>
          <Switch checked={voiceReply} label={t('voice.reply')} onChange={setVoiceReply} />
        </Row>
        {speech.options.length > 1 && <ProviderChoice label={t('voice.output')} {...speech} />}
        <VoiceList />
      </Card>
      <Card title={t('voice.input')} description={t('voice.input_text')}>
        <ProviderChoice label={t('voice.input')} {...hearing} />
        {hearing.shown?.id === 'vosk' && (
          <div className="setup-panel">
            <p className="hint">{t('voice.offline_text')}</p>
            <SpeechModels />
          </div>
        )}
        {hearing.shown?.id === 'gemini' && hearing.shown.status !== 'ready' && (
          <p className="hint setup-panel">{t('voice.gemini_missing')}</p>
        )}
      </Card>
      {alarm && (
        <Card title={t('voice.alarm')}>
          <Row title={t('voice.alarm_sound')}>
            <Switch
              checked={alarm.sound_enabled}
              label={t('voice.alarm_sound')}
              onChange={(enabled) => void saveAlarmPreferences(enabled, alarm.snooze_minutes)}
            />
          </Row>
          <Row title={t('voice.snooze')} description={t('voice.snooze_text')}>
            <Segmented
              value={String(alarm.snooze_minutes)}
              label={t('voice.snooze')}
              onChange={(minutes) =>
                void saveAlarmPreferences(alarm.sound_enabled, Number(minutes))
              }
              options={[...new Set([5, 10, 15, 30, alarm.snooze_minutes])]
                .sort((a, b) => a - b)
                .map((minutes) => ({
                  value: String(minutes),
                  label: t('voice.minutes', { minutes }),
                }))}
            />
          </Row>
        </Card>
      )}
      {liveModels && (
        <Disclosure card title={t('common.advanced')} note={t('live.title')}>
          <p className="hint">{t('voice.live_text')}</p>
          <Row title={t('voice.live_model')}>
            <Select
              value={liveModels.primary}
              aria-label={t('voice.live_model')}
              onChange={(event) => void saveLiveModel(event.target.value, liveModels.auto_fallback)}
            >
              {liveModels.available.map((model) => (
                <option key={model}>{model}</option>
              ))}
            </Select>
          </Row>
          <Row title={t('voice.live_fallback')} description={t('voice.live_fallback_text')}>
            <Switch
              checked={liveModels.auto_fallback}
              label={t('voice.live_fallback')}
              onChange={(enabled) => void saveLiveModel(liveModels.primary, enabled)}
            />
          </Row>
        </Disclosure>
      )}
    </>
  )
}
