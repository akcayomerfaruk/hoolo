import type { MessageKey } from '../../i18n'

export const greeting = (): MessageKey => {
  const hour = new Date().getHours()
  return hour < 5
    ? 'chat.good_night'
    : hour < 12
      ? 'chat.good_morning'
      : hour < 18
        ? 'chat.good_day'
        : 'chat.good_evening'
}
