import { useId, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { TextInput } from './controls'
import { matching } from './matching'

type Props = {
  value: string
  options: readonly string[]
  label: string
  onChange: (value: string) => void
  /** Chosen from the list or confirmed with Enter. */
  onPick?: (value: string) => void
  onFocus?: () => void
  onBlur?: () => void
  id?: string
  placeholder?: string
  maxLength?: number
}

/** Free text with suggestions. */
export function Combobox({
  value,
  options,
  label,
  onChange,
  onPick,
  onFocus,
  onBlur,
  ...rest
}: Props) {
  const listId = useId()
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const found = matching(options, value)
  const shown = open && found.length > 0 && !(found.length === 1 && found[0] === value)

  const pick = (option: string) => {
    onChange(option)
    onPick?.(option)
    setOpen(false)
    setActive(-1)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (step) {
      event.preventDefault()
      setOpen(true)
      setActive((current) => (shown ? (current + step + found.length) % found.length : 0))
    } else if (event.key === 'Enter' && shown && found[active]) {
      event.preventDefault()
      pick(found[active])
    } else if (event.key === 'Enter' && onPick) {
      // Otherwise the surrounding form would do the same once more.
      event.preventDefault()
      setOpen(false)
      onPick(value)
    } else if (event.key === 'Escape' && shown) {
      event.preventDefault()
      event.stopPropagation()
      setOpen(false)
    }
  }

  return (
    <div className="combobox">
      <TextInput
        {...rest}
        role="combobox"
        value={value}
        aria-label={label}
        aria-expanded={shown}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={shown && active >= 0 ? `${listId}-${active}` : undefined}
        onFocus={(event) => {
          event.currentTarget.select()
          setOpen(true)
          onFocus?.()
        }}
        onClick={() => setOpen(true)}
        onBlur={() => {
          setOpen(false)
          setActive(-1)
          onBlur?.()
        }}
        onChange={(event) => {
          onChange(event.target.value)
          setOpen(true)
          setActive(-1)
        }}
        onKeyDown={onKeyDown}
      />
      {shown && (
        <ul
          id={listId}
          role="listbox"
          aria-label={label}
          className="popover combobox-list"
          popover="manual"
          data-open
          ref={(list) => list?.showPopover()}
        >
          {found.map((option, index) => (
            // The field keeps the keyboard, so the list must not take it when it is pressed.
            <li
              key={option}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(option)}
            >
              {option}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
