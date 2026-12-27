import { useEffect, useRef, useState } from 'react'

import { t } from '../../i18n'
import { Button, Field, SecretInput } from '../../ui/controls'
import { ConfirmDialog } from '../../ui/Dialog'
import { errorText } from '../../ui/feedback'
import { Icon } from '../../ui/Icon'
import { saveCredential, settingsStore, testCredential } from './store'

const KEY_PAGE = 'https://aistudio.google.com/apikey'

function SavedKey({ onReplace }: { onReplace: () => void }) {
  const [removing, setRemoving] = useState(false)
  return (
    <div className="key-saved">
      <span className="icon-tile">
        <Icon name="check" size={20} />
      </span>
      <div>
        <strong>{t('ai.key_ready')}</strong>
        <span>{t('ai.key_ready_text')}</span>
      </div>
      <Button onClick={onReplace}>{t('ai.key_replace')}</Button>
      <Button variant="quiet" onClick={() => setRemoving(true)}>
        {t('common.remove')}
      </Button>
      {removing && (
        <ConfirmDialog
          title={t('ai.key_remove_question')}
          confirm={t('common.remove')}
          onCancel={() => setRemoving(false)}
          onConfirm={() => {
            setRemoving(false)
            void saveCredential('gemini_api_key', '')
          }}
        >
          <p>{t('ai.key_remove_text')}</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

/** Three steps to a free key. It is checked with Google first, then kept in the Windows vault. */
export function GeminiKey() {
  const configured = settingsStore.use(
    (state) => state.providers?.credentials.gemini_api_key.configured ?? false,
  )
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [replacing, setReplacing] = useState(false)
  const buttons = useRef<HTMLDivElement>(null)
  // The message pushes the button down, on a small screen out of sight.
  useEffect(() => {
    if (error) buttons.current?.scrollIntoView({ block: 'nearest' })
  }, [error])

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      await testCredential(value.trim())
      if (await saveCredential('gemini_api_key', value.trim())) {
        setValue('')
        setReplacing(false)
      }
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setBusy(false)
    }
  }

  if (configured && !replacing) return <SavedKey onReplace={() => setReplacing(true)} />
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      <ol className="guide">
        <li className="guide-beside">
          <strong>{t('ai.step_page')}</strong>
          <p>{t('ai.step_page_text')}</p>
          <Button
            icon="external"
            onClick={() => void window.hooloDesktop?.openExternalUrl(KEY_PAGE)}
          >
            {t('ai.key_get')}
          </Button>
        </li>
        <li>
          <strong>{t('ai.step_copy')}</strong>
          <p>{t('ai.step_copy_text')}</p>
        </li>
        <li>
          <Field label={t('ai.step_paste')} error={error} hint={t('ai.key_hint')}>
            {(id) => (
              <SecretInput
                id={id}
                value={value}
                placeholder="AIza…"
                onChange={(event) => setValue(event.target.value)}
              />
            )}
          </Field>
          <div className="button-row" ref={buttons}>
            <Button variant="primary" type="submit" busy={busy} disabled={!value.trim()}>
              {t('ai.key_save')}
            </Button>
            {replacing && (
              <Button variant="quiet" onClick={() => setReplacing(false)}>
                {t('common.cancel')}
              </Button>
            )}
          </div>
        </li>
      </ol>
      <p className="hint setup-panel">{t('ai.gemini_text')}</p>
    </form>
  )
}
