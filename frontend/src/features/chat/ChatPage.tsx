import { useCallback, useState } from 'react'
import type { DragEvent } from 'react'

import { t } from '../../i18n'
import { Badge } from '../../ui/layout'
import { IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { Composer } from './Composer'
import { MessageList } from './MessageList'
import { SessionList } from './SessionList'
import { addDocuments, chatStore } from './store'

export function ChatPage() {
  const [dropping, setDropping] = useState(false)
  const [listOpen, setListOpen] = useState(false)
  const { sessions, selectedId, temporary } = chatStore.useFields(
    'sessions',
    'selectedId',
    'temporary',
  )
  const closeList = useCallback(() => setListOpen(false), [])
  const session = sessions.find((item) => item.id === selectedId)

  const onDrop = (event: DragEvent) => {
    event.preventDefault()
    setDropping(false)
    const paths = [...event.dataTransfer.files]
      .map((file) => window.hooloDesktop?.pathForFile(file) ?? '')
      .filter(Boolean)
    void addDocuments(paths)
  }

  return (
    <div className={`chat ${listOpen ? 'is-list-open' : ''}`}>
      <SessionList onChosen={closeList} />
      {listOpen && (
        <button
          type="button"
          className="chat-scrim"
          aria-label={t('common.close')}
          onClick={closeList}
        />
      )}
      <section
        className="conversation"
        aria-label={t('chat.title')}
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes('Files')) return
          event.preventDefault()
          setDropping(true)
        }}
        onDragLeave={(event) =>
          !event.currentTarget.contains(event.relatedTarget as Node | null) && setDropping(false)
        }
        onDrop={onDrop}
      >
        <header className="conversation-header">
          <IconButton
            icon="list"
            label={t('chat.history')}
            className="chat-list-toggle"
            aria-expanded={listOpen}
            onClick={() => setListOpen((open) => !open)}
          />
          <h1>{temporary ? t('chat.temporary') : (session?.title ?? t('chat.new'))}</h1>
          {temporary && <Badge tone="accent">{t('chat.not_saved')}</Badge>}
        </header>
        <MessageList />
        <Composer />
        {dropping && (
          <div className="drop-hint">
            <span className="icon-tile">
              <Icon name="clip" size={28} />
            </span>
            <strong>{t('chat.drop')}</strong>
            <span>{t('chat.drop_types')}</span>
          </div>
        )}
      </section>
    </div>
  )
}
