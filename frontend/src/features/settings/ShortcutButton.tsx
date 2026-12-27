import { useState } from 'react'

import { shortcutFromEvent } from '../../core/shortcuts'
import { t } from '../../i18n'
import { Keys } from '../../ui/layout'

/** Press the new keys while the button is waiting. */
export function ShortcutButton({
  value,
  label,
  onChange,
}: {
  value: string
  label: string
  onChange: (shortcut: string) => void
}) {
  const [waiting, setWaiting] = useState(false)
  return (
    <button
      type="button"
      className={`shortcut ${waiting ? 'is-waiting' : ''}`}
      aria-label={`${label}: ${value}`}
      data-tip={waiting ? undefined : t('shortcuts.change')}
      onClick={() => setWaiting(true)}
      onBlur={() => setWaiting(false)}
      onKeyDown={(event) => {
        if (!waiting || event.key === 'Tab') return
        event.preventDefault()
        event.stopPropagation()
        const shortcut = shortcutFromEvent(event)
        if (event.key === 'Escape') setWaiting(false)
        else if (shortcut) {
          setWaiting(false)
          onChange(shortcut)
        }
      }}
    >
      {waiting ? t('shortcuts.press') : <Keys shortcut={value} />}
    </button>
  )
}
