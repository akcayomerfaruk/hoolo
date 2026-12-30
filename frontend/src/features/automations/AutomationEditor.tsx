import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import type { AutomationDraft } from '../../core/types'
import { t } from '../../i18n'
import { Button, Field, TextInput } from '../../ui/controls'
import { Dialog } from '../../ui/Dialog'
import { errorText } from '../../ui/feedback'
import { Icon } from '../../ui/Icon'
import { loadComputer } from '../computer/store'
import { newTrigger, problemIn, TRIGGERS, withKey } from './catalog'
import { StepList } from './StepList'
import { saveAutomation } from './store'
import { TriggerForm } from './TriggerForm'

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
      <StepList items={items} onChange={setItems} />
      {unattended && (
        <p className="notice notice-warning">
          <Icon name="warning" />
          {t('automations.unattended')}
        </p>
      )}
    </Dialog>
  )
}
