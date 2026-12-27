import { useState } from 'react'

import { t } from '../../i18n'
import { Button, Field, SecretInput, TextInput } from '../../ui/controls'
import { Badge, Card, Disclosure, Row } from '../../ui/layout'
import {
  connectGoogle,
  connectSpotify,
  disconnect,
  saveCredential,
  settingsStore,
  updateGeneral,
} from './store'

const open = (url: string) => void window.hooloDesktop?.openExternalUrl(url)

function Status({ connected }: { connected: boolean }) {
  return connected ? <Badge tone="success">{t('accounts.is_connected')}</Badge> : null
}

function Google() {
  const google = settingsStore.use((state) => state.providers?.credentials.google_workspace)
  const file = settingsStore.use((state) => state.general?.google_client_file ?? '')
  const [busy, setBusy] = useState<string | null>(null)

  const choose = async () => {
    const path = await window.hooloDesktop?.chooseFile('google')
    if (path) await updateGeneral({ google_calendar_creds: path })
  }
  const connect = async (service: 'calendar' | 'gmail') => {
    setBusy(service)
    await connectGoogle(service)
    setBusy(null)
  }

  return (
    <Card title="Google" icon="calendar" description={t('accounts.google_text')}>
      {(['calendar', 'gmail'] as const).map((service) => {
        const connected = Boolean(
          service === 'calendar' ? google?.calendar_connected : google?.gmail_connected,
        )
        return (
          <Row
            key={service}
            title={t(service === 'calendar' ? 'accounts.calendar' : 'accounts.gmail')}
            description={t(
              service === 'calendar' ? 'accounts.calendar_text' : 'accounts.gmail_text',
            )}
          >
            <Status connected={connected} />
            {connected ? (
              <Button variant="quiet" onClick={() => void disconnect(service)}>
                {t('accounts.disconnect')}
              </Button>
            ) : (
              <Button
                disabled={!google?.credentials_ready || busy !== null}
                busy={busy === service}
                onClick={() => void connect(service)}
              >
                {t('accounts.connect')}
              </Button>
            )}
          </Row>
        )
      })}
      <div className="setup-panel">
        <Disclosure
          title={t('accounts.setup')}
          note={t(google?.credentials_ready ? 'accounts.setup_done' : 'accounts.setup_first')}
        >
          <ol className="guide">
            <li>
              <strong>{t('accounts.google_step_create')}</strong>
              <p>{t('accounts.google_step_create_text')}</p>
              <Button
                icon="external"
                onClick={() => open('https://console.cloud.google.com/apis/credentials')}
              >
                {t('accounts.open_page')}
              </Button>
            </li>
            <li>
              <strong>{t('accounts.google_step_file')}</strong>
              <p>{file || t('accounts.google_step_file_text')}</p>
              <Button icon="folder" onClick={() => void choose()}>
                {t('accounts.choose_file')}
              </Button>
            </li>
          </ol>
        </Disclosure>
      </div>
    </Card>
  )
}

function Spotify() {
  const spotify = settingsStore.use((state) => state.providers?.credentials.spotify)
  const savedId = settingsStore.use((state) => state.general?.spotify_client_id ?? '')
  const [clientId, setClientId] = useState(savedId)
  const [secret, setSecret] = useState('')

  const save = async () => {
    const stored =
      clientId.trim() === savedId || (await updateGeneral({ spotify_client_id: clientId.trim() }))
    if (stored && secret.trim() && (await saveCredential('spotify_client_secret', secret.trim())))
      setSecret('')
  }

  return (
    <Card title="Spotify" icon="music" description={t('accounts.spotify_text')}>
      <Row title={t('accounts.account')} description={spotify?.detail}>
        <Status connected={spotify?.connected ?? false} />
        {spotify?.connected ? (
          <>
            <Button variant="quiet" onClick={() => void connectSpotify(true)}>
              {t('accounts.switch')}
            </Button>
            <Button variant="quiet" onClick={() => void disconnect('spotify')}>
              {t('accounts.disconnect')}
            </Button>
          </>
        ) : (
          <Button disabled={!spotify?.configured} onClick={() => void connectSpotify()}>
            {t('accounts.connect')}
          </Button>
        )}
      </Row>
      <div className="setup-panel">
        <Disclosure
          title={t('accounts.setup')}
          note={t(spotify?.configured ? 'accounts.setup_done' : 'accounts.setup_first')}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
          >
            <ol className="guide">
              <li>
                <strong>{t('accounts.spotify_step_create')}</strong>
                <p>
                  {t('accounts.spotify_step_create_text')} <code>{spotify?.redirect_uri}</code>
                </p>
                <Button
                  icon="external"
                  onClick={() => open('https://developer.spotify.com/dashboard')}
                >
                  {t('accounts.open_page')}
                </Button>
              </li>
              <li>
                <strong>{t('accounts.spotify_step_paste')}</strong>
                <div className="field-pair">
                  <Field label="Client ID">
                    {(id) => (
                      <TextInput
                        id={id}
                        value={clientId}
                        onChange={(event) => setClientId(event.target.value)}
                      />
                    )}
                  </Field>
                  <Field label="Client Secret">
                    {(id) => (
                      <SecretInput
                        id={id}
                        value={secret}
                        onChange={(event) => setSecret(event.target.value)}
                      />
                    )}
                  </Field>
                </div>
                <Button
                  variant="primary"
                  type="submit"
                  disabled={!clientId.trim() || (clientId.trim() === savedId && !secret.trim())}
                >
                  {t('common.save')}
                </Button>
              </li>
            </ol>
          </form>
        </Disclosure>
      </div>
    </Card>
  )
}

export function AccountSettings() {
  return (
    <>
      <Google />
      <Spotify />
    </>
  )
}
