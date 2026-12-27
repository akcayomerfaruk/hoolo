import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { formatDate, formatDay, t } from '../i18n'
import { fromIso, isoDay, monthGrid, pad, plusDays } from './calendar'
import { IconButton, Select } from './controls'
import { Icon } from './Icon'
import { Popover } from './Popover'

function Calendar({
  value,
  min,
  onPick,
}: {
  value: string
  min?: string
  onPick: (day: string) => void
}) {
  const [current, setCurrent] = useState(() => (value ? fromIso(value) : new Date()))
  const grid = useRef<HTMLDivElement>(null)
  const today = isoDay(new Date())
  const days = monthGrid(current)

  useEffect(() => grid.current?.querySelector<HTMLElement>('[tabindex="0"]')?.focus(), [current])

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key]
    if (!step) return
    event.preventDefault()
    setCurrent((date) => plusDays(date, step))
  }
  const turn = (months: number) =>
    setCurrent((date) => new Date(date.getFullYear(), date.getMonth() + months, 1, 12))

  return (
    <div className="calendar">
      <header>
        <strong aria-live="polite">
          {formatDate(current, { month: 'long', year: 'numeric' })}
        </strong>
        <IconButton icon="left" label={t('date.previous_month')} onClick={() => turn(-1)} />
        <IconButton icon="right" label={t('date.next_month')} onClick={() => turn(1)} />
      </header>
      <div className="calendar-week" aria-hidden="true">
        {days.slice(0, 7).map((day) => (
          <span key={day.getDay()}>{formatDate(day, { weekday: 'short' })}</span>
        ))}
      </div>
      <div className="calendar-days" ref={grid} onKeyDown={onKeyDown}>
        {days.map((date) => {
          const day = isoDay(date)
          return (
            <button
              type="button"
              key={day}
              className={date.getMonth() === current.getMonth() ? '' : 'is-outside'}
              tabIndex={day === isoDay(current) ? 0 : -1}
              aria-label={formatDate(date, {
                day: 'numeric',
                month: 'long',
                year: 'numeric',
                weekday: 'long',
              })}
              aria-pressed={day === value}
              aria-current={day === today ? 'date' : undefined}
              disabled={Boolean(min) && day < min!}
              onClick={() => onPick(day)}
            >
              {date.getDate()}
            </button>
          )
        })}
      </div>
    </div>
  )
}

type DateInputProps = {
  value: string
  label: string
  onChange: (day: string) => void
  id?: string
  min?: string
  placeholder?: string
  clearable?: boolean
}

/** A day, picked from a calendar or with one of the usual choices. */
export function DateInput({
  value,
  label,
  onChange,
  id,
  min,
  placeholder,
  clearable = false,
}: DateInputProps) {
  const now = new Date()
  const choices = [
    { label: t('date.today'), day: isoDay(now) },
    { label: t('date.tomorrow'), day: isoDay(plusDays(now, 1)) },
    { label: t('date.next_week'), day: isoDay(plusDays(now, 7)) },
  ]
  return (
    <Popover
      label={label}
      className="date-popover"
      trigger={(props) => (
        <button
          type="button"
          id={id}
          className={`input picker-button ${value ? '' : 'is-empty'}`}
          aria-label={`${label}: ${value ? formatDay(fromIso(value)) : (placeholder ?? t('date.choose'))}`}
          {...props}
        >
          <Icon name="calendar" size={17} />
          {value ? formatDay(fromIso(value)) : (placeholder ?? t('date.choose'))}
        </button>
      )}
    >
      {(close) => {
        const pick = (day: string) => {
          onChange(day)
          close()
        }
        return (
          <>
            <div className="chips date-choices">
              {choices.map((choice) => (
                <button
                  type="button"
                  key={choice.day}
                  aria-pressed={choice.day === value}
                  onClick={() => pick(choice.day)}
                >
                  {choice.label}
                </button>
              ))}
              {clearable && value && (
                <button type="button" onClick={() => pick('')}>
                  {t('date.none')}
                </button>
              )}
            </div>
            <Calendar value={value} min={min} onPick={pick} />
          </>
        )
      }}
    </Popover>
  )
}

const HOURS = Array.from({ length: 24 }, (_, hour) => pad(hour))
const MINUTES = Array.from({ length: 12 }, (_, index) => pad(index * 5))

/** "08:30". Every fifth minute can be chosen; another minute that was set before is kept. */
export function TimeInput({
  value,
  label,
  onChange,
}: {
  value: string
  label: string
  onChange: (time: string) => void
}) {
  const [hour, minute] = value.split(':')
  return (
    <span className="input time-input" role="group" aria-label={label}>
      <Icon name="clock" size={17} />
      <Select
        value={hour}
        aria-label={`${label}, ${t('date.hour')}`}
        onChange={(event) => onChange(`${event.target.value}:${minute}`)}
      >
        {HOURS.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </Select>
      <span aria-hidden="true">:</span>
      <Select
        value={minute}
        aria-label={`${label}, ${t('date.minute')}`}
        onChange={(event) => onChange(`${hour}:${event.target.value}`)}
      >
        {[...new Set([...MINUTES, minute])].sort().map((option) => (
          <option key={option}>{option}</option>
        ))}
      </Select>
    </span>
  )
}

/** A moment in local time. */
export function DateTimeInput({
  value,
  label,
  onChange,
}: {
  value: Date
  label: string
  onChange: (value: Date) => void
}) {
  const day = isoDay(value)
  const time = `${pad(value.getHours())}:${pad(value.getMinutes())}`
  return (
    <div className="button-row">
      <DateInput
        value={day}
        min={isoDay(new Date())}
        label={`${label}, ${t('date.day')}`}
        onChange={(next) => onChange(new Date(`${next}T${time}:00`))}
      />
      <TimeInput
        value={time}
        label={label}
        onChange={(next) => onChange(new Date(`${day}T${next}:00`))}
      />
    </div>
  )
}
