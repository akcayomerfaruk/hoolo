import { useEffect, useState } from 'react'
import type { ComponentType } from 'react'

/**
 * A component whose file is loaded when it is first shown, or earlier with `preload`.
 * Once loaded it appears at once. With `lazy` and `Suspense` it would stay empty for 300 ms.
 */
export function onDemand<Props extends object>(load: () => Promise<ComponentType<Props>>) {
  let Loaded: ComponentType<Props> | null = null
  const preload = async () => {
    Loaded ??= await load()
  }

  function OnDemand(props: Props) {
    const [, redraw] = useState(0)
    useEffect(() => {
      if (Loaded) return
      preload().then(
        () => redraw(1),
        (error) =>
          redraw(() => {
            throw error // For the error page.
          }),
      )
    }, [])
    return Loaded ? <Loaded {...props} /> : null
  }
  return Object.assign(OnDemand, { preload })
}
