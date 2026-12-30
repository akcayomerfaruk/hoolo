import { memo, useCallback, useEffect, useMemo, useState } from 'react'

import type { Conversation } from '../../core/types'
import { formatTime, t } from '../../i18n'
import { ConfirmDialog } from '../../ui/Dialog'
import { Button, SearchInput } from '../../ui/controls'
import { showError } from '../../ui/feedback'
import { Menu } from '../../ui/Popover'
import { groupByDay } from './groups'
import {
  chatStore,
  clearHistory,
  deleteSession,
  exportSession,
  openSession,
  renameSession,
  searchSessions,
  startConversation,
  startTemporary,
} from './store'

const SEARCH_DELAY_MS = 250

const SessionItem = memo(function SessionItem({
  session,
  selected,
  onOpen,
  onDelete,
}: {
  session: Conversation
  selected: boolean
  onOpen: (session: Conversation) => void
  onDelete: (session: Conversation) => void
}) {
  const [title, setTitle] = useState<string | null>(null)

  const rename = () => {
    if (title?.trim() && title !== session.title) void renameSession(session.id, title)
    setTitle(null)
  }

  if (title !== null) {
    return (
      <li className="session is-selected">
        <input
          className="input"
          value={title}
          maxLength={80}
          autoFocus
          aria-label={t('chat.name')}
          onChange={(event) => setTitle(event.target.value)}
          onBlur={rename}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
            if (event.key === 'Escape') setTitle(null)
          }}
        />
      </li>
    )
  }
  return (
    <li className={`session ${selected ? 'is-selected' : ''}`}>
      <button
        type="button"
        className="session-open"
        aria-current={selected || undefined}
        onClick={() => onOpen(session)}
      >
        <strong>{session.title}</strong>
        <span>{session.excerpt ?? formatTime(session.started_at)}</span>
      </button>
      <Menu
        label={t('chat.options_named', { title: session.title })}
        items={[
          { label: t('chat.rename'), icon: 'edit', run: () => setTitle(session.title) },
          ...(session.message_count > 0
            ? [
                {
                  label: t('chat.export'),
                  icon: 'download' as const,
                  run: () => void exportSession(session.id),
                },
              ]
            : []),
          ...(session.is_active
            ? []
            : [
                {
                  label: t('chat.delete'),
                  icon: 'trash' as const,
                  danger: true,
                  run: () => onDelete(session),
                },
              ]),
        ]}
      />
    </li>
  )
})

export function SessionList({ onChosen }: { onChosen: () => void }) {
  const { sessions, selectedId, switching } = chatStore.useFields(
    'sessions',
    'selectedId',
    'switching',
  )
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<Conversation[] | null>(null)
  const [deleting, setDeleting] = useState<Conversation | 'all' | null>(null)

  useEffect(() => {
    const words = query.trim()
    if (!words) {
      setFound(null)
      return undefined
    }
    let outdated = false
    const timer = setTimeout(() => {
      searchSessions(words)
        .then((result) => {
          if (!outdated) setFound(result)
        })
        .catch(showError)
    }, SEARCH_DELAY_MS)
    return () => {
      outdated = true
      clearTimeout(timer)
    }
  }, [query])

  const groups = useMemo<Array<[string, Conversation[]]>>(
    () =>
      found
        ? [[t('chat.results', { count: found.length }), found]]
        : groupByDay(
            sessions.filter((session) => session.message_count > 0 || session.id === selectedId),
          ),
    [found, selectedId, sessions],
  )

  const open = useCallback(
    (session: Conversation) => {
      onChosen()
      void openSession(session.id)
    },
    [onChosen],
  )

  return (
    <aside className="sessions" aria-label={t('chat.history')}>
      <div className="sessions-new">
        <Button
          variant="primary"
          icon="plus"
          busy={switching}
          onClick={() => {
            onChosen()
            void startConversation()
          }}
        >
          {t('chat.new')}
        </Button>
        <Menu
          label={t('chat.more')}
          items={[
            {
              label: t('chat.start_temporary'),
              icon: 'incognito',
              run: () => {
                onChosen()
                void startTemporary()
              },
            },
            ...(sessions.some((session) => !session.is_active)
              ? [
                  {
                    label: t('chat.clear'),
                    icon: 'trash' as const,
                    danger: true,
                    run: () => setDeleting('all'),
                  },
                ]
              : []),
          ]}
        />
      </div>
      <SearchInput value={query} onChange={setQuery} label={t('chat.search')} />
      <nav className="sessions-list" aria-label={t('chat.history')}>
        {groups.map(([label, items]) => (
          <section key={label}>
            <h2>{label}</h2>
            <ul>
              {items.map((session) => (
                <SessionItem
                  key={session.id}
                  session={session}
                  selected={session.id === selectedId}
                  onOpen={open}
                  onDelete={setDeleting}
                />
              ))}
            </ul>
          </section>
        ))}
        {groups.length === 0 && <p className="hint">{t('chat.no_history')}</p>}
      </nav>
      {deleting && (
        <ConfirmDialog
          title={t(deleting === 'all' ? 'chat.clear_question' : 'chat.delete_question')}
          confirm={t('common.delete')}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            if (deleting === 'all') void clearHistory()
            else void deleteSession(deleting.id)
            setDeleting(null)
          }}
        >
          <p>
            {deleting === 'all'
              ? t('chat.clear_text')
              : t('chat.delete_text', { title: deleting.title })}
          </p>
        </ConfirmDialog>
      )}
    </aside>
  )
}
