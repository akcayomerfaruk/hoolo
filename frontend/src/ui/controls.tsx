import { useEffect, useId, useState } from 'react'
import type {
  ButtonHTMLAttributes,
  CSSProperties,
  InputHTMLAttributes,
  ReactNode,
  Ref,
  SelectHTMLAttributes,
} from 'react'

import { formatPercent, t } from '../i18n'
import { Icon } from './Icon'
import type { IconName } from './Icon'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'quiet' | 'danger'
  icon?: IconName
  busy?: boolean
  ref?: Ref<HTMLButtonElement>
}

export function Button({
  variant = 'secondary',
  icon,
  busy = false,
  disabled,
  children,
  className = '',
  ...rest
}: ButtonProps) {
  return (
    <button
      type="button"
      className={`button button-${variant} ${className}`}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? (
        <span className="spinner" aria-hidden="true" />
      ) : (
        icon && <Icon name={icon} size={16} />
      )}
      {children}
    </button>
  )
}

type IconButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: IconName
  label: string
  active?: boolean
}

export function IconButton({ icon, label, active, className = '', ...rest }: IconButtonProps) {
  return (
    <button
      type="button"
      className={`icon-button ${active ? 'is-active' : ''} ${className}`}
      aria-label={label}
      data-tip={label}
      {...rest}
    >
      <Icon name={icon} />
    </button>
  )
}

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean
  onChange: (checked: boolean) => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      className="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span />
    </button>
  )
}

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string
  hint?: ReactNode
  error?: string | null
  children: (id: string) => ReactNode
}) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {error ? (
        <p className="field-error" role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="field-hint">{hint}</p>
      )}
    </div>
  )
}

export function TextInput({ className = '', ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      type="text"
      autoComplete="off"
      spellCheck={false}
      className={`input ${className}`}
      {...rest}
    />
  )
}

/** Secrets are never shown unless the user asks for it. */
export function SecretInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false)
  return (
    <div className="input-with-action">
      <TextInput {...props} type={visible ? 'text' : 'password'} />
      <button type="button" onClick={() => setVisible((current) => !current)}>
        {t(visible ? 'common.hide' : 'common.show')}
      </button>
    </div>
  )
}

/** The list is opened and placed by the browser and drawn by us (see controls.css). */
export function Select({
  className = '',
  children,
  ...rest
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`input select ${className}`} {...rest}>
      {children}
    </select>
  )
}

/** Any number of a few choices. */
export function Chips<T extends string>({
  options,
  chosen,
  label,
  onChange,
}: {
  options: Array<{ value: T; label: string }>
  chosen: T[]
  label: string
  onChange: (chosen: T[]) => void
}) {
  return (
    <div className="chips" role="group" aria-label={label}>
      {options.map(({ value, label: name }) => {
        const pressed = chosen.includes(value)
        return (
          <button
            type="button"
            key={value}
            aria-pressed={pressed}
            onClick={() =>
              onChange(pressed ? chosen.filter((item) => item !== value) : [...chosen, value])
            }
          >
            {name}
          </button>
        )
      })}
    </div>
  )
}

/** Sends the value when the user lets go, not for every pixel. */
export function Slider({
  value,
  min = 0,
  label,
  icon,
  onCommit,
}: {
  value: number
  min?: number
  label: string
  icon?: IconName
  onCommit: (value: number) => void
}) {
  const [shown, setShown] = useState(value)
  useEffect(() => setShown(value), [value])
  const commit = () => shown !== value && onCommit(shown)
  const level = ((shown - min) / (100 - min)) * 100
  return (
    <div className="slider">
      {icon && <Icon name={icon} />}
      <input
        type="range"
        min={min}
        max={100}
        value={shown}
        aria-label={label}
        onChange={(event) => setShown(Number(event.target.value))}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
        style={{ '--level': `${level}%` } as CSSProperties}
      />
      <output>{formatPercent(shown)}</output>
    </div>
  )
}

type NumberProps = {
  value: number
  min: number
  max: number
  step?: number
  unit?: string
  label: string
  onChange: (value: number) => void
}

/** A number with buttons for less and more. */
export function NumberInput({ value, min, max, step = 1, unit, label, onChange }: NumberProps) {
  const [text, setText] = useState(String(value))
  const [shown, setShown] = useState(value)
  if (shown !== value) {
    setShown(value)
    setText(String(value))
  }
  const commit = (next: number) => {
    const valid = Math.max(min, Math.min(max, Math.round(Number.isFinite(next) ? next : min)))
    setText(String(valid))
    if (valid !== value) onChange(valid)
  }
  return (
    <span className="number-input">
      <button
        type="button"
        aria-label={t('common.less_of', { name: label })}
        disabled={value <= min}
        onClick={() => commit(value - step)}
      >
        <Icon name="minus" size={16} />
      </button>
      <input
        inputMode="numeric"
        value={text}
        aria-label={label}
        onChange={(event) => setText(event.target.value.replace(/\D/g, ''))}
        onBlur={() => commit(Number(text || min))}
        onKeyDown={(event) => {
          if (event.key === 'Enter') commit(Number(text || min))
          const by = { ArrowUp: step, ArrowDown: -step }[event.key]
          if (by) {
            event.preventDefault()
            commit(value + by)
          }
        }}
      />
      {unit && <span>{unit}</span>}
      <button
        type="button"
        aria-label={t('common.more_of', { name: label })}
        disabled={value >= max}
        onClick={() => commit(value + step)}
      >
        <Icon name="plus" size={16} />
      </button>
    </span>
  )
}

/** Several short words, each one removable. Enter or a comma adds what was written. */
export function TagInput({
  id,
  values,
  label,
  placeholder,
  onChange,
}: {
  id?: string
  values: string[]
  label: string
  placeholder?: string
  onChange: (values: string[]) => void
}) {
  const [text, setText] = useState('')
  const add = () => {
    const known = new Set(values.map((value) => value.toLocaleLowerCase()))
    const added = text
      .split(',')
      .map((value) => value.trim())
      .filter((value) => value && !known.has(value.toLocaleLowerCase()))
    if (added.length) onChange([...values, ...new Set(added)])
    setText('')
  }
  return (
    <div className="input tag-input">
      {values.map((value) => (
        <span key={value}>
          {value}
          <button
            type="button"
            aria-label={t('common.remove_named', { name: value })}
            onClick={() => onChange(values.filter((item) => item !== value))}
          >
            <Icon name="close" size={13} />
          </button>
        </span>
      ))}
      <input
        id={id}
        value={text}
        aria-label={label}
        placeholder={placeholder}
        maxLength={80}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => setText(event.target.value)}
        onBlur={add}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ',') {
            event.preventDefault()
            add()
          }
          if (event.key === 'Backspace' && !text && values.length) onChange(values.slice(0, -1))
        }}
      />
    </div>
  )
}

type Choice<T extends string> = { value: T; label: string }

/** A short list of options that are all visible at once. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: Choice<T>[]
  onChange: (value: T) => void
  label: string
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          type="button"
          key={option.value}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

type OptionProps = {
  title: string
  text?: ReactNode
  icon?: IconName
  tags?: ReactNode
  checked: boolean
  onSelect: () => void
}

/** One of a few choices that deserve an explanation. Belongs in a group with the role `radiogroup`. */
export function OptionCard({ title, text, icon, tags, checked, onSelect }: OptionProps) {
  return (
    <button
      type="button"
      role="radio"
      className={`option ${icon ? '' : 'option-simple'}`}
      aria-checked={checked}
      onClick={onSelect}
    >
      <span className="option-mark" aria-hidden="true">
        <Icon name="check" size={13} />
      </span>
      {icon && (
        <span className="icon-tile">
          <Icon name={icon} size={20} />
        </span>
      )}
      <strong>{title}</strong>
      {text && <span>{text}</span>}
      {tags && <span className="option-tags">{tags}</span>}
    </button>
  )
}

export function SearchInput({
  value,
  onChange,
  label,
}: {
  value: string
  onChange: (value: string) => void
  label: string
}) {
  return (
    <div className="search">
      <Icon name="search" size={15} />
      <input
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={label}
        aria-label={label}
        autoComplete="off"
        spellCheck={false}
      />
      {value && <IconButton icon="close" label={t('common.clear')} onClick={() => onChange('')} />}
    </div>
  )
}
