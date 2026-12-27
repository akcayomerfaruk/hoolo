import { useEffect, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { createPortal } from 'react-dom'

import { t } from '../i18n'
import { Button, IconButton } from './controls'

const FOCUSABLE =
  'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex="0"]'

/** A list or calendar inside the dialog closes first. */
const pickerIsOpen = () =>
  document.querySelector('.popover[data-open]') !== null ||
  (typeof CSS !== 'undefined' &&
    CSS.supports?.('selector(select:open)') &&
    document.querySelector('select:open') !== null)

type Props = {
  title: string
  children?: ReactNode
  footer?: ReactNode
  /** Leave out when the user has to choose one of the buttons. */
  onClose?: () => void
  size?: 'small' | 'medium' | 'large'
  role?: 'dialog' | 'alertdialog'
}

/** Keeps the keyboard inside while open and gives the focus back afterwards. */
export function Dialog({
  title,
  children,
  footer,
  onClose,
  size = 'medium',
  role = 'dialog',
}: Props) {
  const panel = useRef<HTMLElement>(null)
  const titleId = useId()
  const close = useRef(onClose)
  close.current = onClose

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const element = panel.current
    const preferred =
      element?.querySelector<HTMLElement>('[data-autofocus]') ??
      element?.querySelector<HTMLElement>(FOCUSABLE)
    ;(preferred ?? element)?.focus()

    const onKeyDown = (event: KeyboardEvent) => {
      if (!element) return
      // Only the dialog on top reacts.
      const open = document.querySelectorAll('.dialog')
      if (open[open.length - 1] !== element) return
      if (event.key === 'Escape' && pickerIsOpen()) return
      if (event.key === 'Escape' && close.current) {
        event.preventDefault()
        event.stopImmediatePropagation()
        close.current()
      }
      if (event.key !== 'Tab') return
      const items = [...element.querySelectorAll<HTMLElement>(FOCUSABLE)]
      const first = items[0]
      const last = items[items.length - 1]
      const outside = !element.contains(document.activeElement)
      if (
        event.shiftKey
          ? document.activeElement === first || outside
          : document.activeElement === last || outside
      ) {
        event.preventDefault()
        ;(event.shiftKey ? last : first)?.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => {
      window.removeEventListener('keydown', onKeyDown, true)
      previous?.focus?.()
    }
  }, [])

  return createPortal(
    <div
      className="dialog-backdrop"
      onMouseDown={(event) => event.target === event.currentTarget && onClose?.()}
    >
      <section
        className={`dialog dialog-${size}`}
        role={role}
        aria-modal="true"
        aria-labelledby={titleId}
        ref={panel}
        tabIndex={-1}
      >
        <header>
          <h2 id={titleId}>{title}</h2>
          {onClose && <IconButton icon="close" label={t('common.close')} onClick={onClose} />}
        </header>
        <div className="dialog-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </section>
    </div>,
    document.body,
  )
}

type ConfirmProps = {
  title: string
  children: ReactNode
  confirm: string
  danger?: boolean
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}

export function ConfirmDialog({
  title,
  children,
  confirm,
  danger = true,
  busy,
  onConfirm,
  onCancel,
}: ConfirmProps) {
  return (
    <Dialog
      title={title}
      size="small"
      role="alertdialog"
      onClose={onCancel}
      footer={
        <>
          <Button onClick={onCancel} data-autofocus>
            {t('common.cancel')}
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={onConfirm} busy={busy}>
            {confirm}
          </Button>
        </>
      }
    >
      <div className="dialog-text">{children}</div>
    </Dialog>
  )
}
