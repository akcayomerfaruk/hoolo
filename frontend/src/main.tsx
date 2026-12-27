import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import { setTheme, themeStore } from './core/theme'
import { ErrorBoundary } from './ErrorBoundary'
import { currentLanguage, setLanguage } from './i18n'
import './styles/index.css'

setTheme(themeStore.get().theme)
setLanguage(currentLanguage())

// Around the companion in the corner the user's own program stays visible.
document.documentElement.classList.toggle('is-pet', window.location.hash.startsWith('#pet'))

// Nothing moves in a window nobody sees; that would only use the battery.
window.hooloDesktop?.onSeen((seen) => document.documentElement.classList.toggle('is-away', !seen))

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
