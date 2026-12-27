import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'

import { t } from './i18n'
import { Figure } from './features/companion/Figure'
import { Button } from './ui/controls'

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Hoolo interface error', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <main className="crash" role="alert">
        <Figure kind="logo" mood="sad" />
        <h1>{t('error.crash')}</h1>
        <p>{t('error.crash_text')}</p>
        <Button variant="primary" onClick={() => window.location.reload()}>
          {t('error.reload')}
        </Button>
      </main>
    )
  }
}
