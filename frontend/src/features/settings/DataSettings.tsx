import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import { formatBytes, formatMoment, t } from '../../i18n'
import { Button, Field, TextInput } from '../../ui/controls'
import { ConfirmDialog, Dialog } from '../../ui/Dialog'
import { Card } from '../../ui/layout'
import { attempt, toast } from '../../ui/feedback'

type Summary = {
  folder: string
  version: string
  database: number
  backups: number
  models: number
}
type Restore = { created_at: string; conversations: number }

function EraseDialog({ onClose }: { onClose: () => void }) {
  const word = t('data.erase_word')
  const [typed, setTyped] = useState('')
  const erase = () =>
    attempt(async () => {
      await client.request('data.erase', { confirmation: 'ERASE' })
      localStorage.clear()
      await window.hooloDesktop?.restart({ forget: true })
    })
  return (
    <Dialog
      title={t('data.erase_question')}
      size="small"
      role="alertdialog"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="danger"
            disabled={typed.trim().toLocaleUpperCase('tr-TR') !== word}
            onClick={() => void erase()}
          >
            {t('data.erase')}
          </Button>
        </>
      }
    >
      <p>{t('data.erase_text')}</p>
      <Field label={t('data.erase_type', { word })}>
        {(id) => (
          <TextInput
            id={id}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            data-autofocus
          />
        )}
      </Field>
    </Dialog>
  )
}

export function DataSettings() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [restore, setRestore] = useState<Restore | null>(null)
  const [erasing, setErasing] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(
    () =>
      client.whenOnline(
        () => void attempt(async () => setSummary(await client.request<Summary>('data.summary'))),
      ),
    [],
  )

  const backUp = async () => {
    const path = await window.hooloDesktop?.chooseBackupTarget()
    if (!path) return
    setBusy(true)
    await attempt(
      () => client.request('data.export', { path }, { timeoutMs: 120_000 }),
      t('data.backup_done'),
    )
    setBusy(false)
  }
  const chooseBackup = async () => {
    const path = await window.hooloDesktop?.chooseFile('backup')
    if (path)
      await attempt(async () =>
        setRestore(await client.request<Restore>('data.restore', { path }, { timeoutMs: 120_000 })),
      )
  }
  const exportLogs = () =>
    attempt(async () => {
      const result = await window.hooloDesktop?.exportTechnicalLogs()
      if (result?.exported) toast('success', t('data.logs_done'))
    })

  return (
    <>
      <Card title={t('data.backup')} icon="shield" description={t('data.backup_text')}>
        <div className="button-row">
          <Button variant="primary" icon="download" busy={busy} onClick={() => void backUp()}>
            {t('data.backup_create')}
          </Button>
          <Button icon="upload" onClick={() => void chooseBackup()}>
            {t('data.restore')}
          </Button>
        </div>
      </Card>
      <Card
        title={t('data.where')}
        icon="folder"
        description={summary?.folder}
        actions={
          <Button onClick={() => void window.hooloDesktop?.openFolder('data')}>
            {t('data.open_folder')}
          </Button>
        }
      >
        {summary && (
          <div className="stats">
            <div>
              <strong>{formatBytes(summary.database)}</strong>
              <span>{t('data.size_data')}</span>
            </div>
            <div>
              <strong>{formatBytes(summary.backups)}</strong>
              <span>{t('data.size_backups')}</span>
            </div>
            <div>
              <strong>{formatBytes(summary.models)}</strong>
              <span>{t('data.size_models')}</span>
            </div>
          </div>
        )}
      </Card>
      <Card
        title={t('data.logs')}
        icon="note"
        description={t('data.logs_text')}
        actions={<Button onClick={() => void exportLogs()}>{t('data.logs_export')}</Button>}
      />
      <Card
        title={t('data.erase')}
        description={t('data.erase_about')}
        className="card-danger"
        actions={
          <Button variant="danger" icon="trash" onClick={() => setErasing(true)}>
            {t('data.erase')}
          </Button>
        }
      />
      {erasing && <EraseDialog onClose={() => setErasing(false)} />}
      {restore && (
        <ConfirmDialog
          title={t('data.restore_question')}
          confirm={t('data.restore_confirm')}
          danger={false}
          onCancel={() => setRestore(null)}
          onConfirm={() => void window.hooloDesktop?.restart()}
        >
          <p>
            {t('data.restore_text', {
              date: restore.created_at ? formatMoment(restore.created_at) : '—',
              count: restore.conversations,
            })}
          </p>
        </ConfirmDialog>
      )}
    </>
  )
}
