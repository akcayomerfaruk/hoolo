import { useId, useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'

import { IconButton } from './controls'
import { Icon } from './Icon'
import type { IconName } from './Icon'

/** What the opening button needs; the browser connects both and keeps the panel inside the window. */
export type PopoverTrigger = { popoverTarget: string; 'aria-expanded': boolean }

type PopoverProps = {
  label: string
  trigger: (props: PopoverTrigger) => ReactNode
  children: (close: () => void) => ReactNode
  role?: 'dialog' | 'menu'
  align?: 'start' | 'end'
  className?: string
}

/** A small panel next to its button. A click outside or Escape closes it. */
export function Popover({
  label,
  trigger,
  children,
  role = 'dialog',
  align = 'start',
  className = '',
}: PopoverProps) {
  const id = useId()
  const panel = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  return (
    <>
      {trigger({ popoverTarget: id, 'aria-expanded': open })}
      <div
        ref={panel}
        id={id}
        popover="auto"
        role={role}
        aria-label={label}
        className={`popover popover-${align} ${className}`}
        data-open={open || undefined}
        onBeforeToggle={(event) => {
          if (event.newState === 'open') setOpen(true)
        }}
        onToggle={(event) => {
          // Only what is on screen can take the focus, and what had it must still be there when the browser gives it back.
          if (event.newState === 'open')
            panel.current?.querySelector<HTMLElement>('[role="menuitem"], [tabindex="0"]')?.focus()
          else setOpen(false)
        }}
      >
        {open && children(() => panel.current?.hidePopover())}
      </div>
    </>
  )
}

export type MenuItem = { label: string; icon?: IconName; danger?: boolean; run: () => void }

export function MenuItems({ items, close }: { items: MenuItem[]; close: () => void }) {
  const list = useRef<HTMLDivElement>(null)

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (!step) return
    event.preventDefault()
    const buttons = [...(list.current?.querySelectorAll('button') ?? [])]
    const position = buttons.indexOf(document.activeElement as HTMLButtonElement)
    buttons.at((position + step) % buttons.length)?.focus()
  }

  return (
    <div className="menu" ref={list} onKeyDown={onKeyDown}>
      {items.map((item) => (
        <button
          type="button"
          role="menuitem"
          key={item.label}
          className={item.danger ? 'is-danger' : ''}
          onClick={() => {
            close()
            item.run()
          }}
        >
          {item.icon && <Icon name={item.icon} size={17} />}
          {item.label}
        </button>
      ))}
    </div>
  )
}

/** Rarely needed actions, so they do not fill the page. */
export function Menu({
  label,
  items,
  className = '',
}: {
  label: string
  items: MenuItem[]
  className?: string
}) {
  return (
    <Popover
      label={label}
      role="menu"
      align="end"
      trigger={(props) => (
        <IconButton
          icon="more"
          label={label}
          className={className}
          aria-haspopup="menu"
          {...props}
        />
      )}
    >
      {(close) => <MenuItems items={items} close={close} />}
    </Popover>
  )
}
