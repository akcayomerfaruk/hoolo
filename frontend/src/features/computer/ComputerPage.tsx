import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import type { FileOperation } from '../../core/types'
import { formatBytes, formatMoment, formatPercent, t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Button, IconButton, SearchInput, Slider, Switch, TextInput } from '../../ui/controls'
import { ConfirmDialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import type { IconName } from '../../ui/Icon'
import { Badge, Card, Disclosure, Meter, Page } from '../../ui/layout'
import { settingsStore, updateGeneral } from '../settings/store'
import { AppInput } from './AppInput'
import {
  applyLayout,
  arrangeWindows,
  clearClipboard,
  computerStore,
  copyClipboard,
  deleteLayout,
  loadClipboard,
  loadComputer,
  measure,
  openApp,
  pressMedia,
  saveLayout,
  setBrightness,
  setVolume,
  undoFiles,
  runPower,
} from './store'

const POWER: Array<{ action: 'lock' | 'sleep' | 'restart' | 'shutdown'; icon: IconName }> = [
  { action: 'lock', icon: 'lock' },
  { action: 'sleep', icon: 'moon' },
  { action: 'restart', icon: 'refresh' },
  { action: 'shutdown', icon: 'power' },
]

function QuickControls() {
  const status = computerStore.use((state) => state.status)
  const [confirming, setConfirming] = useState<'shutdown' | 'restart' | null>(null)

  return (
    <div className="card-grid">
      <Card
        title={t('computer.sound')}
        className="volume-card"
        actions={
          status?.volume && (
            <IconButton
              icon={status.volume.muted ? 'mute' : 'volume'}
              active={!status.volume.muted}
              label={t(status.volume.muted ? 'computer.unmute' : 'computer.mute')}
              onClick={() => void setVolume({ muted: !status.volume?.muted })}
            />
          )
        }
      >
        {status?.volume ? (
          <Slider
            value={status.volume.level}
            label={t('computer.volume')}
            onCommit={(level) => void setVolume({ level })}
          />
        ) : (
          status && <p className="hint">{t('computer.no_volume')}</p>
        )}
        <div className="media-row">
          <IconButton
            icon="previous"
            label={t('media.previous')}
            onClick={() => void pressMedia('previous')}
          />
          <IconButton
            icon="play"
            className="media-play"
            label={t('media.play_pause')}
            onClick={() => void pressMedia('play_pause')}
          />
          <IconButton icon="next" label={t('media.next')} onClick={() => void pressMedia('next')} />
          <IconButton icon="stop" label={t('media.stop')} onClick={() => void pressMedia('stop')} />
        </div>
      </Card>

      <Card title={t('computer.screen')}>
        {status?.brightness != null ? (
          <Slider
            value={status.brightness}
            min={5}
            icon="sun"
            label={t('computer.brightness')}
            onCommit={(level) => void setBrightness(level)}
          />
        ) : (
          status && <p className="hint">{t('computer.no_brightness')}</p>
        )}
        <div className="tile-row">
          {POWER.map(({ action, icon }) => (
            <button
              type="button"
              key={action}
              onClick={() =>
                action === 'lock' || action === 'sleep'
                  ? void runPower(action)
                  : setConfirming(action)
              }
            >
              <Icon name={icon} size={21} />
              {t(`power.${action}` as MessageKey)}
            </button>
          ))}
        </div>
      </Card>

      {confirming && (
        <ConfirmDialog
          title={t(
            confirming === 'shutdown' ? 'computer.shutdown_question' : 'computer.restart_question',
          )}
          confirm={t(`power.${confirming}` as MessageKey)}
          onCancel={() => setConfirming(null)}
          onConfirm={() => {
            void runPower(confirming)
            setConfirming(null)
          }}
        >
          <p>{t('computer.power_text')}</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

function OpenApp() {
  const [app, setApp] = useState('')
  const open = async (name: string) => {
    if (name.trim().length >= 2 && (await openApp(name))) setApp('')
  }
  return (
    <Card title={t('computer.open_app')} icon="app">
      <form
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault()
          void open(app)
        }}
      >
        <AppInput value={app} onChange={setApp} onPick={(name) => void open(name)} />
        <Button variant="primary" onClick={() => void open(app)} disabled={app.trim().length < 2}>
          {t('common.open')}
        </Button>
      </form>
    </Card>
  )
}

function Windows() {
  const layouts = computerStore.use((state) => state.status?.layouts ?? null)
  const [name, setName] = useState('')
  return (
    <Card
      title={t('computer.windows')}
      icon="tiles"
      description={t('computer.windows_text')}
      actions={
        <div className="button-row">
          <Button onClick={() => void arrangeWindows('tile')}>{t('computer.tile')}</Button>
          <Button onClick={() => void arrangeWindows('minimize_all')}>
            {t('computer.minimize_all')}
          </Button>
        </div>
      }
    >
      <form
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault()
          void saveLayout(name.trim()).then((saved) => saved && setName(''))
        }}
      >
        <TextInput
          value={name}
          maxLength={60}
          placeholder={t('computer.layout_name')}
          aria-label={t('computer.layout_name')}
          onChange={(event) => setName(event.target.value)}
        />
        <Button type="submit" disabled={!name.trim()}>
          {t('computer.save_layout')}
        </Button>
      </form>
      {layouts && layouts.length > 0 && (
        <ul className="plain-list">
          {layouts.map((layout) => (
            <li key={layout.name}>
              <div>
                <strong>{layout.name}</strong>
                <span>{t('computer.window_count', { count: layout.windows ?? 0 })}</span>
              </div>
              <Button onClick={() => void applyLayout(layout.name)}>{t('computer.apply')}</Button>
              <IconButton
                icon="trash"
                label={t('computer.delete_layout', { name: layout.name })}
                onClick={() => void deleteLayout(layout.name)}
              />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function FileHistory({ operations }: { operations: FileOperation[] }) {
  return (
    <Card title={t('computer.files')} icon="folder" description={t('computer.files_text')}>
      {operations.length === 0 ? (
        <p className="hint">{t('computer.no_files')}</p>
      ) : (
        <ul className="plain-list">
          {operations.map((item) => (
            <li key={item.id}>
              <div>
                <strong>{item.title}</strong>
                <span>
                  {formatMoment(item.created_at)} ·{' '}
                  {t('computer.file_count', { count: item.files })}
                </span>
              </div>
              {item.undone_at ? (
                <Badge>{t('computer.undone')}</Badge>
              ) : (
                <Button icon="undo" onClick={() => void undoFiles(item.id)}>
                  {t('computer.undo')}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function Clipboard() {
  const enabled = settingsStore.use((state) => state.general?.clipboard_history_enabled ?? false)
  const entries = computerStore.use((state) => state.clipboard)
  const [query, setQuery] = useState('')

  useEffect(() => {
    if (!enabled) return undefined
    const timer = setTimeout(() => void loadClipboard(query), 200)
    return () => clearTimeout(timer)
  }, [enabled, query])

  return (
    <Card
      title={t('computer.clipboard')}
      icon="copy"
      description={t('computer.clipboard_text')}
      actions={
        <Switch
          checked={enabled}
          label={t('computer.clipboard')}
          onChange={(value) => void updateGeneral({ clipboard_history_enabled: value })}
        />
      }
    >
      {enabled && (
        <>
          <div className="inline-form">
            <SearchInput value={query} onChange={setQuery} label={t('computer.search_clipboard')} />
            <IconButton
              icon="refresh"
              label={t('common.refresh')}
              onClick={() => void loadClipboard(query)}
            />
            <Button icon="trash" disabled={!entries.length} onClick={() => void clearClipboard()}>
              {t('common.clear')}
            </Button>
          </div>
          {entries.length === 0 ? (
            <p className="hint">{t('computer.clipboard_empty')}</p>
          ) : (
            <ul className="clipboard-list">
              {entries.map((entry) => (
                <li key={entry.id}>
                  <button type="button" onClick={() => void copyClipboard(entry.id)}>
                    <span>{entry.text}</span>
                    <Icon name="copy" size={16} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  )
}

function Health() {
  const { disk, performance, measuring } = computerStore.useFields(
    'disk',
    'performance',
    'measuring',
  )
  const largest = disk?.folders[0]?.size ?? 1
  return (
    <div className="card-grid">
      <Card
        title={t('computer.disk')}
        icon="database"
        description={
          disk
            ? t('computer.disk_free', {
                free: formatBytes(disk.free),
                total: formatBytes(disk.total),
              })
            : t('computer.disk_text')
        }
        actions={
          <Button
            busy={measuring === 'disk'}
            disabled={measuring !== null}
            onClick={() => void measure('disk')}
          >
            {t('computer.measure')}
          </Button>
        }
      >
        {disk && (
          <>
            <Meter value={disk.percent} label={t('computer.disk')} />
            <ul className="bar-list">
              {disk.folders.map((folder) => (
                <li key={folder.path} title={folder.path}>
                  <span>{folder.name}</span>
                  <span>
                    {folder.complete ? '' : '> '}
                    {formatBytes(folder.size)}
                  </span>
                  <i style={{ width: `${(folder.size / largest) * 100}%` }} />
                </li>
              ))}
            </ul>
            <p className="hint">{t('computer.temporary', { size: formatBytes(disk.temporary) })}</p>
          </>
        )}
      </Card>
      <Card
        title={t('computer.performance')}
        icon="bolt"
        description={t('computer.performance_text')}
        actions={
          <Button
            busy={measuring === 'performance'}
            disabled={measuring !== null}
            onClick={() => void measure('performance')}
          >
            {t('computer.measure')}
          </Button>
        }
      >
        {performance && (
          <table className="table">
            <thead>
              <tr>
                <th>{t('computer.program')}</th>
                <th>{t('computer.cpu')}</th>
                <th>{t('computer.memory')}</th>
              </tr>
            </thead>
            <tbody>
              {performance.programs.map((program) => (
                <tr key={program.name}>
                  <td>{program.name}</td>
                  <td>{formatPercent(program.cpu, 1)}</td>
                  <td>{formatBytes(program.memory)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {performance !== null && performance.startup.length > 0 && (
          <Disclosure title={t('computer.startup')} note={String(performance.startup.length)}>
            <p className="hint">{performance.startup.map((item) => item.name).join(', ')}</p>
          </Disclosure>
        )}
      </Card>
    </div>
  )
}

export function ComputerPage() {
  const operations = computerStore.use((state) => state.status?.file_operations)
  useEffect(() => client.whenOnline(() => void loadComputer()), [])
  return (
    <Page title={t('nav.computer')} description={t('computer.description')}>
      <QuickControls />
      <OpenApp />
      <Windows />
      <Clipboard />
      <FileHistory operations={operations ?? []} />
      <Health />
    </Page>
  )
}
