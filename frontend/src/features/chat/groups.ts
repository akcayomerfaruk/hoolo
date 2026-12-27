import type { Conversation } from '../../core/types'
import { daysFromToday, formatDate, t } from '../../i18n'

export const groupByDay = (sessions: Conversation[]): Array<[string, Conversation[]]> => {
  const groups = new Map<string, Conversation[]>()
  const newestFirst = [...sessions].sort(
    (a, b) => b.started_at.localeCompare(a.started_at) || b.id - a.id,
  )
  for (const session of newestFirst) {
    const days = daysFromToday(session.started_at)
    const label =
      days === 0
        ? t('date.today')
        : days === -1
          ? t('date.yesterday')
          : days > -7
            ? t('date.this_week')
            : formatDate(session.started_at, { month: 'long', year: 'numeric' })
    groups.set(label, [...(groups.get(label) ?? []), session])
  }
  return [...groups]
}
