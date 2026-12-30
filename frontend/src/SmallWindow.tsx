import { connectTools } from './features/approvals/store'
import { connectChat } from './features/chat/store'
import { PetWindow } from './features/companion/PetWindow'
import { connectControl } from './features/control/store'
import { connectFocus } from './features/focus/store'
import { QuickWindow } from './features/quick/QuickWindow'
import { connectSettings } from './features/settings/store'
import { languageStore } from './i18n'
import { useBackend } from './useBackend'

const CONNECTIONS = [
  connectChat,
  connectSettings,
  connectTools,
  () => connectFocus(false),
  () => connectControl(false),
]

/** The quick question and the companion in the corner. */
export function SmallWindow({ kind }: { kind: 'quick' | 'pet' }) {
  const language = languageStore.use((state) => state.language)
  useBackend(CONNECTIONS)
  // Every text is read again when the language changes.
  return kind === 'quick' ? <QuickWindow key={language} /> : <PetWindow key={language} />
}
