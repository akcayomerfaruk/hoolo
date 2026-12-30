import { useEffect } from 'react'

import { client } from './core/client'

/** Opens the connection of this window and listens to what its parts need. The list must not change. */
export const useBackend = (connections: ReadonlyArray<() => () => void>) =>
  useEffect(() => {
    const stops = connections.map((connect) => connect())
    client.start()
    return () => {
      stops.forEach((stop) => stop())
      client.stop()
    }
  }, [connections])
