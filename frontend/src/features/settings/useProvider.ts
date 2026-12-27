import { useEffect, useState } from 'react'

import type { ProviderKind } from '../../core/types'
import { selectProvider, settingsStore } from './store'

/** Which option is open, and whether it is still waiting to be set up. An option chosen before it is ready is used as soon as it is. */
export function useProvider(kind: ProviderKind) {
  const options = settingsStore.use((state) => state.providers?.groups[kind]) ?? []
  const [picked, setPicked] = useState<string | null>(null)
  const shown =
    options.find((option) => option.id === picked) ?? options.find((option) => option.selected)
  const canSwitch = Boolean(picked && shown && shown.can_select && !shown.selected)
  const id = shown?.id

  useEffect(() => {
    if (canSwitch && id) void selectProvider(kind, id)
  }, [canSwitch, id, kind])

  return { options, shown, pick: setPicked }
}
