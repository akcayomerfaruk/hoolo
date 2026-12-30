import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import { formatNumber, t } from '../../i18n'
import { Button, Field, IconButton, Select, TextInput } from '../../ui/controls'
import { Badge, Card, Disclosure } from '../../ui/layout'
import { GeminiKey } from './GeminiKey'
import { ProviderChoice } from './ProviderChoice'
import { loadProviders, saveModelOrder, settingsStore, updateGeneral } from './store'
import { useProvider } from './useProvider'

/** How many tokens the model on this computer keeps in mind. */
const CONTEXTS = [8_192, 16_384, 32_768, 65_536]

function OllamaSetup() {
  const general = settingsStore.use((state) => state.general)
  const detail = settingsStore.use(
    (state) => state.providers?.groups.llm.find((option) => option.id === 'ollama')?.detail,
  )
  const [model, setModel] = useState(general?.ollama_model ?? '')
  const [url, setUrl] = useState(general?.ollama_base_url ?? '')
  const [context, setContext] = useState(general?.ollama_context ?? CONTEXTS[1])
  const [checking, setChecking] = useState(false)

  const check = async () => {
    setChecking(true)
    const chosen = {
      ollama_model: model.trim(),
      ollama_base_url: url.trim(),
      ollama_context: context,
    }
    const changed =
      chosen.ollama_model !== general?.ollama_model ||
      chosen.ollama_base_url !== general.ollama_base_url ||
      chosen.ollama_context !== general.ollama_context
    if (!changed || (await updateGeneral(chosen))) await loadProviders(true).catch(() => undefined)
    setChecking(false)
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void check()
      }}
    >
      <ol className="guide">
        <li>
          <strong>{t('ai.ollama_step_get')}</strong>
          <p>{t('ai.ollama_step_get_text')}</p>
          <Button
            icon="external"
            onClick={() => void window.hooloDesktop?.openExternalUrl('https://ollama.com/download')}
          >
            {t('ai.ollama_get')}
          </Button>
        </li>
        <li>
          <Field label={t('ai.ollama_model')} hint={t('ai.ollama_hint')}>
            {(id) => (
              <TextInput id={id} value={model} onChange={(event) => setModel(event.target.value)} />
            )}
          </Field>
          <Disclosure title={t('common.advanced')}>
            <Field label={t('ai.ollama_url')}>
              {(id) => (
                <TextInput id={id} value={url} onChange={(event) => setUrl(event.target.value)} />
              )}
            </Field>
            <Field label={t('ai.ollama_context')} hint={t('ai.ollama_context_hint')}>
              {(id) => (
                <Select
                  id={id}
                  value={context}
                  onChange={(event) => setContext(Number(event.target.value))}
                >
                  {CONTEXTS.map((tokens) => (
                    <option key={tokens} value={tokens}>
                      {t('ai.ollama_context_size', { count: tokens / 1024 })}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </Disclosure>
        </li>
        <li>
          <strong>{t('ai.ollama_step_check')}</strong>
          {detail && <p>{detail}</p>}
          <Button
            variant="primary"
            type="submit"
            busy={checking}
            disabled={!model.trim() || !url.trim()}
          >
            {t('ai.ollama_check')}
          </Button>
        </li>
      </ol>
    </form>
  )
}

/** Choose who answers and set it up right below. Also a step of the first start. */
export function AiChoice() {
  const choice = useProvider('llm')
  // Ollama may have been started since the last look.
  useEffect(() => void loadProviders(true).catch(() => undefined), [])
  return (
    <>
      <ProviderChoice label={t('ai.who')} {...choice} />
      <div className="onboarding-panel">
        {choice.shown?.id === 'ollama' ? <OllamaSetup /> : <GeminiKey />}
      </div>
    </>
  )
}

function ModelOrder() {
  const models = settingsStore.use((state) => state.providers?.gemini_models)
  const [order, setOrder] = useState<string[]>([])
  const savedKey = models ? [models.primary, ...models.fallbacks].join('|') : ''
  useEffect(() => setOrder(savedKey.split('|').filter(Boolean)), [savedKey])

  const move = (index: number, by: number) => {
    const next = [...order]
    const [model] = next.splice(index, 1)
    next.splice(index + by, 0, model)
    setOrder(next)
    void saveModelOrder(next)
  }

  return (
    <ol className="model-order">
      {order.map((model, index) => (
        <li key={model}>
          <span>{model}</span>
          {models?.active === model ? (
            <Badge tone="accent">{t('provider.in_use')}</Badge>
          ) : (
            <Button variant="quiet" onClick={() => client.send('gemini.model.select', { model })}>
              {t('ai.use_now')}
            </Button>
          )}
          <IconButton
            icon="up"
            label={t('ai.model_up', { model })}
            disabled={index === 0}
            onClick={() => move(index, -1)}
          />
          <IconButton
            icon="down"
            label={t('ai.model_down', { model })}
            disabled={index === order.length - 1}
            onClick={() => move(index, 1)}
          />
        </li>
      ))}
    </ol>
  )
}

export function AiSettings() {
  const system = settingsStore.use((state) => state.system)
  return (
    <>
      <div>
        <AiChoice />
      </div>
      {system && (
        <Card title={t('ai.usage')} description={t('ai.usage_text')}>
          <div className="stats">
            <div>
              <strong>{formatNumber(system.provider.request_count)}</strong>
              <span>{t('ai.requests')}</span>
            </div>
            <div>
              <strong>{formatNumber(system.provider.total_tokens)}</strong>
              <span>{t('ai.tokens')}</span>
            </div>
          </div>
          {system.provider.last_error_message && (
            <p className="field-error">{system.provider.last_error_message}</p>
          )}
        </Card>
      )}
      <Disclosure card title={t('common.advanced')} note={t('ai.models')}>
        <p className="hint">{t('ai.models_text')}</p>
        <ModelOrder />
      </Disclosure>
    </>
  )
}
