import type { ReactNode } from 'react'

import { Icon } from './Icon'
import type { IconName } from './Icon'

export function Page({
  title,
  description,
  actions,
  children,
}: {
  title: string
  description?: string
  actions?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="page" aria-label={title}>
      <header className="page-header">
        <div>
          <h1>{title}</h1>
          {description && <p>{description}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </header>
      <div className="page-body">{children}</div>
    </section>
  )
}

type CardProps = {
  title?: string
  description?: ReactNode
  icon?: IconName
  actions?: ReactNode
  children?: ReactNode
  className?: string
}

export function Card({ title, description, icon, actions, children, className = '' }: CardProps) {
  return (
    <section className={`card ${className}`} aria-label={title}>
      {(title || actions) && (
        <header className="card-header">
          <div className="card-title">
            {icon && (
              <span className="icon-tile">
                <Icon name={icon} size={20} />
              </span>
            )}
            <div>
              {title && <h2>{title}</h2>}
              {description && <p>{description}</p>}
            </div>
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

/** Things few people need: one line until it is opened. */
export function Disclosure({
  title,
  note,
  card = false,
  children,
}: {
  title: string
  note?: string
  card?: boolean
  children: ReactNode
}) {
  return (
    <details className={`disclosure ${card ? 'card' : ''}`}>
      <summary>
        <Icon name="right" size={16} />
        {title}
        {note && <small>{note}</small>}
      </summary>
      <div>{children}</div>
    </details>
  )
}

/** "Ctrl+Shift+Space" as three keys. */
export function Keys({ shortcut }: { shortcut: string }) {
  return (
    <span className="keys">
      {shortcut.split('+').map((key) => (
        <kbd key={key}>{key}</kbd>
      ))}
    </span>
  )
}

/** One setting: what it is on the left, its control on the right. */
export function Row({
  title,
  description,
  children,
}: {
  title: string
  description?: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="row">
      <div className="row-text">
        <strong>{title}</strong>
        {description && <p>{description}</p>}
      </div>
      {children && <div className="row-control">{children}</div>}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  children,
  action,
}: {
  icon: IconName
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Icon name={icon} size={24} />
      </span>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

export function Badge({
  tone = 'neutral',
  children,
}: {
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'accent'
  children: ReactNode
}) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Meter({ value, label }: { value: number; label: string }) {
  const percent = Math.max(0, Math.min(100, value))
  return (
    <div
      className="meter"
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(percent)}
    >
      <span style={{ width: `${percent}%` }} />
    </div>
  )
}

export function Loading({ label }: { label: string }) {
  return (
    <p className="loading" role="status">
      <span className="spinner" aria-hidden="true" />
      {label}
    </p>
  )
}
