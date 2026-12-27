import { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { search, searchable } from './choices'
import type { Choice } from './choices'
import { Icon } from './Icon'
import { Popover } from './Popover'

/** India has 3700 cities. Only the rows around the visible ones exist, so every list opens at once. */
const ROWS = 30
const ROWS_ABOVE = 10
/** As in controls.css. */
const ROW_HEIGHT = 36

type Props = {
  label: string
  /** What is chosen now, as the user reads it. */
  value: string
  /** The id of the present choice; names alone can repeat. */
  chosen?: string
  choices: readonly Choice[]
  placeholder: string
  searchLabel: string
  /** Said when nothing was found. */
  nothing: string
  onChange: (choice: Choice) => void
  id?: string
  disabled?: boolean
}

function SearchList({
  label,
  chosen,
  choices,
  searchLabel,
  nothing,
  onPick,
}: Omit<Props, 'value' | 'placeholder' | 'onChange'> & { onPick: (choice: Choice) => void }) {
  const listId = useId()
  const items = useMemo(() => searchable(choices), [choices])
  const [text, setText] = useState('')
  const found = useMemo(() => search(items, text), [items, text])
  const [active, setActive] = useState(() =>
    Math.max(
      0,
      found.findIndex((choice) => choice.id === chosen),
    ),
  )
  const list = useRef<HTMLUListElement>(null)
  const [first, setFirst] = useState(() => Math.max(0, active - ROWS_ABOVE))
  const rows = found.slice(first, first + ROWS)

  const showRowsAt = (top: number) =>
    setFirst(Math.max(0, Math.floor(top / ROW_HEIGHT) - ROWS_ABOVE))

  /** Moves the list only as far as needed to see the row, or puts it in the middle. */
  const scrollTo = (index: number, isCentred = false) => {
    if (!list.current) return
    const { scrollTop, clientHeight } = list.current
    const top = index * ROW_HEIGHT
    const lowest = top + ROW_HEIGHT - clientHeight
    list.current.scrollTop = isCentred
      ? (top + lowest) / 2
      : Math.max(lowest, Math.min(top, scrollTop))
    showRowsAt(list.current.scrollTop)
  }

  // The list opens where the present choice is. It can only scroll once it is on the screen, which is in the next frame.
  const start = useRef(active)
  useEffect(() => {
    const frame = requestAnimationFrame(() => scrollTo(start.current, true))
    return () => cancelAnimationFrame(frame)
  }, [])

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (step && found.length) {
      event.preventDefault()
      const next = (active + step + found.length) % found.length
      setActive(next)
      scrollTo(next)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      if (found[active]) onPick(found[active])
    }
  }

  return (
    <>
      <div className="search">
        <Icon name="search" size={17} />
        <input
          type="text"
          role="combobox"
          tabIndex={0}
          autoComplete="off"
          spellCheck={false}
          maxLength={80}
          value={text}
          placeholder={searchLabel}
          aria-label={searchLabel}
          aria-expanded
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={found[active] ? `${listId}-${active}` : undefined}
          onChange={(event) => {
            setText(event.target.value)
            setActive(0)
            scrollTo(0)
          }}
          onKeyDown={onKeyDown}
        />
      </div>
      <ul
        ref={list}
        id={listId}
        role="listbox"
        aria-label={label}
        onScroll={(event) => showRowsAt(event.currentTarget.scrollTop)}
      >
        <li role="presentation" style={{ height: first * ROW_HEIGHT }} />
        {rows.map((choice, position) => (
          <li
            key={choice.id}
            id={`${listId}-${first + position}`}
            role="option"
            aria-selected={first + position === active}
            aria-setsize={found.length}
            aria-posinset={first + position + 1}
            // The search field keeps the keyboard.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onPick(choice)}
          >
            <span>{choice.label}</span>
            {choice.hint && <small>{choice.hint}</small>}
            {choice.id === chosen && <Icon name="check" size={16} />}
          </li>
        ))}
        <li
          role="presentation"
          style={{ height: (found.length - first - rows.length) * ROW_HEIGHT }}
        />
      </ul>
      {found.length === 0 && <p role="status">{nothing}</p>}
    </>
  )
}

/** A list too long to scroll through: it opens with a search field on top. */
export function SearchSelect({ id, value, disabled, placeholder, onChange, ...list }: Props) {
  const { label } = list
  return (
    <Popover
      label={label}
      className="search-select-panel"
      trigger={(props) => (
        <button
          type="button"
          id={id}
          disabled={disabled}
          className={`input search-select ${value ? '' : 'is-empty'}`}
          aria-haspopup="dialog"
          aria-label={`${label}: ${value || placeholder}`}
          {...props}
        >
          <span>{value || placeholder}</span>
          <Icon name="down" size={16} />
        </button>
      )}
    >
      {(close) => (
        <SearchList
          {...list}
          onPick={(choice) => {
            close()
            onChange(choice)
          }}
        />
      )}
    </Popover>
  )
}
