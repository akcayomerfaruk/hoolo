import { useCallback, useEffect, useState } from 'react'

import { client } from '../../core/client'
import type { MemoryCategory, MemoryFact, Personalization, ToolRisk } from '../../core/types'
import { currentLanguage, t, toolName } from '../../i18n'
import type { MessageKey } from '../../i18n'
import {
  Button,
  Field,
  IconButton,
  Segmented,
  Select,
  Switch,
  TagInput,
  TextInput,
} from '../../ui/controls'
import { TimeInput } from '../../ui/dates'
import { ConfirmDialog, Dialog } from '../../ui/Dialog'
import { attempt } from '../../ui/feedback'
import { Badge, Card, Disclosure, Row } from '../../ui/layout'
import { saveScreenPolicy, settingsStore, updateGeneral } from './store'

const CATEGORIES: MemoryCategory[] = ['identity', 'preference', 'project', 'note']

function FactDialog({
  fact,
  onClose,
  onSaved,
}: {
  fact: MemoryFact
  onClose: () => void
  onSaved: () => void
}) {
  const [draft, setDraft] = useState(fact)
  const save = () =>
    attempt(async () => {
      const { id, category, key, value, priority } = draft
      await client.request('memory.update', { fact_id: id, category, key, value, priority })
      onSaved()
      onClose()
    })
  return (
    <Dialog
      title={t('memory.edit')}
      size="small"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            disabled={!draft.key.trim() || !draft.value.trim()}
            onClick={() => void save()}
          >
            {t('common.save')}
          </Button>
        </>
      }
    >
      <Field label={t('memory.key')}>
        {(id) => (
          <TextInput
            id={id}
            value={draft.key}
            onChange={(event) => setDraft({ ...draft, key: event.target.value })}
          />
        )}
      </Field>
      <Field label={t('memory.value')}>
        {(id) => (
          <TextInput
            id={id}
            value={draft.value}
            onChange={(event) => setDraft({ ...draft, value: event.target.value })}
          />
        )}
      </Field>
      <Field label={t('memory.category')}>
        {(id) => (
          <Select
            id={id}
            value={draft.category}
            onChange={(event) =>
              setDraft({ ...draft, category: event.target.value as MemoryCategory })
            }
          >
            {CATEGORIES.map((category) => (
              <option value={category} key={category}>
                {t(`memory.${category}` as MessageKey)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </Dialog>
  )
}

function Memory() {
  const [facts, setFacts] = useState<MemoryFact[]>([])
  const [editing, setEditing] = useState<MemoryFact | null>(null)
  const [deleting, setDeleting] = useState<MemoryFact | null>(null)
  const load = useCallback(
    () =>
      void attempt(async () =>
        setFacts((await client.request<{ facts: MemoryFact[] }>('memory.list')).facts),
      ),
    [],
  )

  useEffect(() => {
    const stops = [client.whenOnline(load), client.on('memory.updated', load)]
    return () => stops.forEach((stop) => stop())
  }, [load])

  return (
    <Card title={t('memory.title')} icon="book" description={t('memory.text')}>
      {facts.length === 0 ? (
        <p className="hint">{t('memory.empty')}</p>
      ) : (
        <ul className="plain-list">
          {facts.map((fact) => (
            <li key={fact.id}>
              <div>
                <strong>{fact.key}</strong>
                <span>{fact.value}</span>
              </div>
              <Badge>{t(`memory.${fact.category}` as MessageKey)}</Badge>
              <IconButton
                icon="edit"
                label={t('memory.edit_named', { name: fact.key })}
                onClick={() => setEditing(fact)}
              />
              <IconButton
                icon="trash"
                label={t('memory.delete_named', { name: fact.key })}
                onClick={() => setDeleting(fact)}
              />
            </li>
          ))}
        </ul>
      )}
      {editing && <FactDialog fact={editing} onClose={() => setEditing(null)} onSaved={load} />}
      {deleting && (
        <ConfirmDialog
          title={t('memory.delete_question')}
          confirm={t('common.delete')}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            void attempt(() => client.request('memory.delete', { fact_id: deleting.id }))
            setDeleting(null)
          }}
        >
          <p>
            {deleting.key}: {deleting.value}
          </p>
        </ConfirmDialog>
      )}
    </Card>
  )
}

type Topics = { interests: string[]; excluded_topics: string[] }

function Suggestions() {
  const [settings, setSettings] = useState<Personalization | null>(null)
  const [topics, setTopics] = useState<Topics>({ interests: [], excluded_topics: [] })

  useEffect(
    () =>
      client.whenOnline(
        () =>
          void attempt(async () => {
            const [personalization, research] = await Promise.all([
              client.request<{ settings: Personalization }>('personalization.get'),
              client.request<{ preferences: Topics }>('research.preferences.get'),
            ])
            setSettings(personalization.settings)
            setTopics(research.preferences)
          }),
      ),
    [],
  )

  const update = (changes: Partial<Personalization>) => {
    if (!settings) return
    const next = { ...settings, ...changes }
    setSettings(next)
    const { proactive_enabled, quiet_start, quiet_end, proactive_frequency, proactive_topics } =
      next
    void attempt(() =>
      client.request('personalization.update', {
        proactive_enabled,
        quiet_start,
        quiet_end,
        proactive_frequency,
        proactive_topics,
      }),
    )
  }
  const updateTopics = (changes: Partial<Topics>) => {
    const { interests, excluded_topics } = { ...topics, ...changes }
    setTopics({ interests, excluded_topics })
    void attempt(() =>
      client.request('research.preferences.update', { interests, excluded_topics }),
    )
  }

  if (!settings) return null
  return (
    <Card title={t('suggest.title')} icon="sparkle" description={t('suggest.text')}>
      <Row title={t('suggest.enabled')} description={t('suggest.enabled_text')}>
        <Switch
          checked={settings.proactive_enabled}
          label={t('suggest.enabled')}
          onChange={(value) => update({ proactive_enabled: value })}
        />
      </Row>
      {settings.proactive_enabled && (
        <>
          <Row title={t('suggest.quiet')}>
            <TimeInput
              value={settings.quiet_start}
              label={t('suggest.quiet_start')}
              onChange={(quiet_start) => update({ quiet_start })}
            />
            <span aria-hidden="true">–</span>
            <TimeInput
              value={settings.quiet_end}
              label={t('suggest.quiet_end')}
              onChange={(quiet_end) => update({ quiet_end })}
            />
          </Row>
          <Row title={t('suggest.frequency')}>
            <Segmented
              value={settings.proactive_frequency}
              label={t('suggest.frequency')}
              onChange={(value) => update({ proactive_frequency: value })}
              options={[
                { value: 'low', label: t('suggest.low') },
                { value: 'daily', label: t('suggest.daily') },
                { value: 'high', label: t('suggest.high') },
              ]}
            />
          </Row>
        </>
      )}
      <div className="setup-panel field-pair">
        <Field label={t('suggest.interests')}>
          {(id) => (
            <TagInput
              id={id}
              values={topics.interests}
              label={t('suggest.interests')}
              placeholder={t('common.type_and_enter')}
              onChange={(interests) => updateTopics({ interests })}
            />
          )}
        </Field>
        <Field label={t('suggest.excluded')}>
          {(id) => (
            <TagInput
              id={id}
              values={topics.excluded_topics}
              label={t('suggest.excluded')}
              placeholder={t('common.type_and_enter')}
              onChange={(excluded_topics) => updateTopics({ excluded_topics })}
            />
          )}
        </Field>
      </div>
    </Card>
  )
}

/** Banks, password managers and other windows Hoolo never reads or sees. */
function PrivateApps() {
  const saved = settingsStore.use((state) => state.general?.private_apps ?? '')
  const names = saved
    .split(',')
    .map((name) => name.trim())
    .filter(Boolean)
  return (
    <Card title={t('privacy.private')} icon="eye" description={t('privacy.private_text')}>
      <TagInput
        values={names}
        label={t('privacy.private')}
        placeholder={t('privacy.private_add')}
        onChange={(values) => void updateGeneral({ private_apps: values.join(', ') })}
      />
    </Card>
  )
}

function ControlSwitch({ allowed }: { allowed: boolean }) {
  const enabled = settingsStore.use((state) => state.general?.screen_control_enabled ?? false)
  const [asking, setAsking] = useState(false)
  return (
    <Row
      title={t('privacy.control')}
      description={t(allowed ? 'privacy.control_text' : 'privacy.control_denied')}
    >
      <Switch
        checked={enabled && allowed}
        disabled={!allowed}
        label={t('privacy.control')}
        onChange={(value) =>
          value ? setAsking(true) : void updateGeneral({ screen_control_enabled: false })
        }
      />
      {asking && (
        <ConfirmDialog
          title={t('privacy.control_question')}
          confirm={t('privacy.control_on')}
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false)
            void updateGeneral({ screen_control_enabled: true })
          }}
        >
          <p>{t('privacy.control_how')}</p>
          <p>{t('privacy.control_risk')}</p>
          <p>{t('privacy.control_stop')}</p>
        </ConfirmDialog>
      )}
    </Row>
  )
}

export function PrivacySettings() {
  const security = settingsStore.use((state) => state.security)
  const risky = new Set<ToolRisk>(security?.approval_required_for)
  return (
    <>
      <Card
        title={t('privacy.permissions')}
        icon="shield"
        description={t('privacy.permissions_text')}
      >
        <Row title={t('privacy.screen')} description={t('privacy.screen_text')}>
          <Segmented
            value={security?.screen_capture_policy ?? 'ask'}
            label={t('privacy.screen')}
            onChange={(policy) => void saveScreenPolicy(policy)}
            options={[
              { value: 'ask', label: t('privacy.ask') },
              { value: 'deny', label: t('privacy.deny') },
            ]}
          />
        </Row>
        <ControlSwitch allowed={security?.screen_capture_policy !== 'deny'} />
        <div className="setup-panel">
          <Disclosure
            title={t('privacy.tools')}
            note={t('privacy.tools_count', { count: security?.tools.length ?? 0 })}
          >
            <ul className="plain-list">
              {[...(security?.tools ?? [])]
                .sort((a, b) => toolName(a.name).localeCompare(toolName(b.name), currentLanguage()))
                .map((tool) => (
                  <li key={tool.name}>
                    <div>
                      <strong>{toolName(tool.name)}</strong>
                      {!tool.enabled && <span>{t('privacy.tool_off')}</span>}
                    </div>
                    <Badge
                      tone={
                        !tool.enabled
                          ? 'neutral'
                          : tool.risks.some((risk) => risky.has(risk))
                            ? 'warning'
                            : 'success'
                      }
                    >
                      {t(
                        !tool.enabled
                          ? 'common.off'
                          : tool.risks.some((risk) => risky.has(risk))
                            ? 'privacy.asks'
                            : 'privacy.free',
                      )}
                    </Badge>
                  </li>
                ))}
            </ul>
          </Disclosure>
        </div>
      </Card>
      <PrivateApps />
      <Memory />
      <Suggestions />
    </>
  )
}
