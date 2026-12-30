import { memo, useEffect, useRef } from 'react'

import { t } from '../../i18n'
import { Button } from '../../ui/controls'
import { respond, toolStore } from '../approvals/store'
import { Markdown } from '../chat/Markdown'
import { chatStore } from '../chat/store'
import type { ChatMessage } from '../chat/store'
import { Thinking } from '../chat/Thinking'

export function PetApproval() {
  const approval = toolStore.use((state) => state.approval)
  if (!approval) return null
  return (
    <section className="pet-approval" role="alertdialog" aria-label={t('approval.title')}>
      <strong>{t('approval.title')}</strong>
      <p>{approval.summary}</p>
      <div className="button-row">
        <Button onClick={() => void respond(false)}>{t('approval.deny')}</Button>
        <Button
          variant={approval.risk === 'delete' ? 'danger' : 'primary'}
          onClick={() => void respond(true)}
        >
          {t('approval.allow')}
        </Button>
      </div>
    </section>
  )
}

const PetMessage = memo(function PetMessage({ message }: { message: ChatMessage }) {
  return (
    <div className={`pet-message pet-message-${message.sender}`}>
      {message.sender === 'user' ? message.text : <Markdown content={message.text} />}
    </div>
  )
})

/** What was said since the panel was opened, and the answer that is being written. */
export function PetAnswers({ messages, talking }: { messages: ChatMessage[]; talking: boolean }) {
  const { partial, agentState } = chatStore.useFields('partial', 'agentState')
  const approval = toolStore.use((state) => state.approval)
  const list = useRef<HTMLDivElement>(null)
  const busy = agentState === 'THINKING'

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight })
  }, [messages.length, partial, busy, approval])

  return (
    <div className="pet-answers" ref={list} aria-live="polite">
      {messages.length === 0 && !approval && (
        <p className="hint">{t(talking ? 'pet.hint_talking' : 'pet.hint')}</p>
      )}
      {messages.map((message) => (
        <PetMessage key={message.id} message={message} />
      ))}
      {busy && partial && (
        <div className="pet-message pet-message-hoolo" aria-live="off">
          <Markdown content={partial} />
        </div>
      )}
      {busy && <Thinking />}
      <PetApproval />
    </div>
  )
}
