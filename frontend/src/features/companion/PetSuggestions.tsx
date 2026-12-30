import { t } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { chatStore, removeDocument } from '../chat/store'
import type { Pointed } from './pet'

/** What the next question is about: documents, and text read from the screen. */
export function PetAttachments({ pointed }: { pointed: Pointed | null }) {
  const attachments = chatStore.use((state) => state.attachments)
  if (!attachments.length) return null
  return (
    <ul className="pet-chips">
      {attachments.map((item) => (
        <li key={item.key}>
          <span title={item.key.startsWith('pointed') ? pointed?.sentence : undefined}>
            {item.name}
          </span>
          <IconButton
            icon="close"
            label={t('common.remove')}
            onClick={() => removeDocument(item)}
          />
        </li>
      ))}
    </ul>
  )
}

/** Usual questions about a word: before it was asked about, and afterwards. */
export function PetSuggestions({
  answered,
  onAsk,
  onSave,
}: {
  answered: boolean
  onAsk: (question: string) => void
  onSave: () => void
}) {
  const waitsForQuestion = chatStore.use((state) =>
    state.attachments.some((item) => item.key.startsWith('pointed')),
  )
  if (!waitsForQuestion && !answered) return null
  return (
    <div className="pet-suggestions">
      {waitsForQuestion ? (
        <>
          <Button onClick={() => onAsk(t('pet.ask_meaning'))}>{t('pet.meaning')}</Button>
          <Button onClick={() => onAsk(t('pet.ask_translation'))}>{t('pet.translate')}</Button>
          <Button icon="book" onClick={() => onAsk(t('pet.ask_save_new'))}>
            {t('common.save')}
          </Button>
        </>
      ) : (
        <Button icon="book" onClick={onSave}>
          {t('pet.save')}
        </Button>
      )}
    </div>
  )
}
