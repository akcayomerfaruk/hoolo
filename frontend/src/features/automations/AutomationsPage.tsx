import { useState } from 'react'

import type { Automation, AutomationDraft, AutomationRun } from '../../core/types'
import { formatMoment, t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, Switch } from '../../ui/controls'
import { ConfirmDialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import { Badge, Card, EmptyState, Loading, Page } from '../../ui/layout'
import { Menu } from '../../ui/Popover'
import { settingsStore, updateDesktop } from '../settings/store'
import { AutomationEditor } from './AutomationEditor'
import { newTrigger, TEMPLATES, triggerIcon } from './catalog'
import {
  automationStore,
  cancelAutomation,
  deleteAutomation,
  runAutomation,
  toggleAutomation,
} from './store'

const RUN_STATUS: Record<
  AutomationRun['status'],
  { label: MessageKey; tone: 'success' | 'danger' | 'warning' | 'neutral' | 'accent' }
> = {
  running: { label: 'automations.run_running', tone: 'accent' },
  completed: { label: 'automations.run_completed', tone: 'success' },
  failed: { label: 'automations.run_failed', tone: 'danger' },
  cancelled: { label: 'automations.run_cancelled', tone: 'neutral' },
  missed: { label: 'automations.missed', tone: 'warning' },
  interrupted: { label: 'automations.interrupted', tone: 'warning' },
}

const emptyDraft = (): AutomationDraft => ({
  title: '',
  trigger: newTrigger('schedule'),
  steps: [],
  enabled: true,
})

function AutomationCard({
  automation,
  onEdit,
  onDelete,
}: {
  automation: Automation
  onEdit: () => void
  onDelete: () => void
}) {
  const running = automationStore.use((state) => state.running).includes(automation.id)
  return (
    <article
      className={`automation ${automation.enabled ? '' : 'is-disabled'}`}
      aria-label={automation.title}
    >
      <header>
        <span className="icon-tile">
          <Icon name={triggerIcon(automation.trigger.kind)} size={20} />
        </span>
        <div>
          <h3>{automation.title}</h3>
          <p>{automation.trigger_text}</p>
        </div>
        <Switch
          checked={automation.enabled}
          label={t('automations.enable_named', { title: automation.title })}
          onChange={(enabled) => void toggleAutomation(automation.id, enabled)}
        />
      </header>
      <ol>
        {automation.step_texts.map((text, index) => (
          <li key={index}>{text}</li>
        ))}
      </ol>
      <footer>
        <span>
          {automation.enabled && automation.next_run_at
            ? t('automations.next', { time: formatMoment(automation.next_run_at) })
            : automation.last_run_at
              ? t('automations.last', { time: formatMoment(automation.last_run_at) })
              : ''}
        </span>
        {running ? (
          <Button icon="stop" onClick={() => void cancelAutomation(automation.id)}>
            {t('common.stop')}
          </Button>
        ) : (
          <Button icon="play" onClick={() => void runAutomation(automation.id)}>
            {t('automations.run')}
          </Button>
        )}
        <Menu
          label={t('automations.options_named', { title: automation.title })}
          items={[
            { label: t('common.edit'), icon: 'edit', run: onEdit },
            { label: t('common.delete'), icon: 'trash', danger: true, run: onDelete },
          ]}
        />
      </footer>
    </article>
  )
}

function RunRow({ run }: { run: AutomationRun }) {
  const status = RUN_STATUS[run.status]
  return (
    <li>
      <details>
        <summary>
          <Icon name="right" size={15} />
          <strong>{run.title}</strong>
          <span>{formatMoment(run.started_at)}</span>
          <Badge tone={status.tone}>{t(status.label)}</Badge>
        </summary>
        <ul>
          {run.results.map((result, index) => (
            <li key={index} className={result.ok ? '' : 'field-error'}>
              {result.step}
              {result.message && result.message !== result.step ? ` — ${result.message}` : ''}
            </li>
          ))}
        </ul>
      </details>
    </li>
  )
}

export function AutomationsPage() {
  const { automations, runs, loaded } = automationStore.useFields('automations', 'runs', 'loaded')
  const desktop = settingsStore.use((state) => state.desktop)
  const [editing, setEditing] = useState<{ draft: AutomationDraft; id?: string } | null>(null)
  const [deleting, setDeleting] = useState<Automation | null>(null)

  const templates = (
    <div className="template-grid">
      {TEMPLATES.map((template) => (
        <button
          type="button"
          key={template.title}
          onClick={() => setEditing({ draft: template.draft() })}
        >
          <span className="icon-tile">
            <Icon name={template.icon} size={20} />
          </span>
          <strong>{t(template.title)}</strong>
          <span>{t(template.text)}</span>
        </button>
      ))}
    </div>
  )

  return (
    <Page
      title={t('nav.automations')}
      description={t('automations.description')}
      actions={
        <Button variant="primary" icon="plus" onClick={() => setEditing({ draft: emptyDraft() })}>
          {t('automations.new')}
        </Button>
      }
    >
      {desktop &&
        !desktop.background &&
        automations.some((item) => item.enabled && item.trigger.kind !== 'manual') && (
          <div className="notice">
            <Icon name="info" />
            <p>{t('automations.background_hint')}</p>
            <Button onClick={() => void updateDesktop({ background: true })}>
              {t('automations.background_enable')}
            </Button>
          </div>
        )}
      {!loaded ? (
        <Loading label={t('common.loading')} />
      ) : automations.length === 0 ? (
        <EmptyState icon="bolt" title={t('automations.empty')}>
          {t('automations.empty_text')}
        </EmptyState>
      ) : (
        <div className="automation-grid">
          {automations.map((item) => (
            <AutomationCard
              key={item.id}
              automation={item}
              onDelete={() => setDeleting(item)}
              onEdit={() =>
                setEditing({
                  draft: {
                    title: item.title,
                    trigger: item.trigger,
                    steps: item.steps,
                    enabled: item.enabled,
                  },
                  id: item.id,
                })
              }
            />
          ))}
        </div>
      )}
      <div className="section-title">
        <h2>{t('automations.templates')}</h2>
        <p>{t('automations.templates_text')}</p>
      </div>
      {templates}
      {runs.length > 0 && (
        <Card title={t('automations.history')}>
          <ul className="run-list">
            {runs.slice(0, 20).map((run) => (
              <RunRow key={run.id} run={run} />
            ))}
          </ul>
        </Card>
      )}

      {editing && (
        <AutomationEditor
          initial={editing.draft}
          id={editing.id}
          onClose={() => setEditing(null)}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={t('automations.delete_question')}
          confirm={t('common.delete')}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            void deleteAutomation(deleting.id)
            setDeleting(null)
          }}
        >
          <p>{deleting.title}</p>
        </ConfirmDialog>
      )}
    </Page>
  )
}
