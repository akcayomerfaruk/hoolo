import { useEffect, useState } from 'react'

import type { ToolRisk } from '../../core/types'
import { t, toolName } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button } from '../../ui/controls'
import { Dialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import { cancelExecution, respond, toolStore } from './store'

const RISKS: Record<ToolRisk, MessageKey> = {
  read: 'risk.read',
  open: 'risk.open',
  write: 'risk.write',
  delete: 'risk.delete',
  external_read: 'risk.external_read',
  external_send: 'risk.external_send',
  screen_capture: 'risk.screen_capture',
}

/** Nothing risky happens before the user answers here. */
export function ToolApprovalDialog() {
  const approval = toolStore.use((state) => state.approval)
  const [remaining, setRemaining] = useState(0)

  useEffect(() => {
    if (!approval) return undefined
    const end = Date.now() + approval.timeout_seconds * 1000
    const tick = () => setRemaining(Math.max(0, Math.ceil((end - Date.now()) / 1000)))
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [approval])

  if (!approval) return null
  return (
    <Dialog
      title={t('approval.title')}
      size="small"
      role="alertdialog"
      footer={
        <>
          <span className="approval-time">{t('approval.remaining', { seconds: remaining })}</span>
          <Button onClick={() => void respond(false)} data-autofocus>
            {t('approval.deny')}
          </Button>
          <Button
            variant={approval.risk === 'delete' ? 'danger' : 'primary'}
            onClick={() => void respond(true)}
          >
            {t('approval.allow')}
          </Button>
        </>
      }
    >
      <p className="approval-summary">{approval.summary}</p>
      <p className="approval-risk">
        <Icon name="shield" size={20} />
        {t(RISKS[approval.risk] ?? 'risk.write')}
      </p>
    </Dialog>
  )
}

export function ToolActivity() {
  const execution = toolStore.use((state) => state.execution)
  const [visible, setVisible] = useState(false)

  // Quick tools finish before anyone could read this.
  useEffect(() => {
    setVisible(false)
    if (!execution) return undefined
    const timer = setTimeout(() => setVisible(true), 600)
    return () => clearTimeout(timer)
  }, [execution])

  if (!execution || !visible) return null
  return (
    <div className="tool-activity" role="status">
      <span className="spinner" aria-hidden="true" />
      {t('approval.running', { name: toolName(execution.name) })}
      <Button variant="quiet" onClick={cancelExecution}>
        {t('common.cancel')}
      </Button>
    </div>
  )
}
