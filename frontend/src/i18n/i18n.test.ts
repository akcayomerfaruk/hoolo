import { describe, expect, it, vi } from 'vitest'

import { DEFAULT_SHORTCUTS } from '../core/shortcuts'
import { PAGES } from '../core/route'
import { THEMES } from '../core/theme'
import { BRIEFING_ITEMS } from '../features/automations/catalog'
import { PARTS_OF_SPEECH } from '../features/words/store'
import { en } from './en'
import { daysFromToday, formatBytes, formatPercent, parseDate, setLanguage, t } from './index'
import { tr } from './tr'

const keys = Object.keys(tr) as Array<keyof typeof tr>
const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort()

describe('texts', () => {
  it('has every text in both languages with the same blanks', () => {
    expect(Object.keys(en).sort()).toEqual([...keys].sort())
    for (const key of keys) {
      expect(en[key].trim(), key).not.toBe('')
      expect(placeholders(en[key]), key).toEqual(placeholders(tr[key]))
    }
  })

  it('has the texts whose names are put together while running', () => {
    const composed = [
      ...PAGES.map((page) => `nav.${page}`),
      ...THEMES.map((theme) => `theme.${theme.id}`),
      ...Object.keys(DEFAULT_SHORTCUTS).map((action) => `shortcuts.${action}`),
      ...BRIEFING_ITEMS.map((item) => `briefing.${item}`),
      ...['identity', 'preference', 'project', 'note'].map((category) => `memory.${category}`),
      ...['lock', 'sleep', 'shutdown', 'restart'].map((action) => `power.${action}`),
      ...['startup', 'alarm', 'manual'].map((kind) => `trigger.${kind}_text`),
      ...PARTS_OF_SPEECH.map((part) => `speech.${part}`),
      ...['logo', 'cat', 'owl', 'robot'].map((kind) => `figure.${kind}`),
    ]
    for (const key of composed) expect(keys, key).toContain(key)
  })

  it('uses every text somewhere', () => {
    const sources = Object.entries(
      import.meta.glob('../**/*.{ts,tsx}', {
        query: '?raw',
        import: 'default',
        eager: true,
      }) as Record<string, string>,
    )
      .filter(([file]) => !/\.test\.|\/(tr|en)\.ts$|^\.\/(tr|en)\.ts$/.test(file))
      .map(([, source]) => source)
      .join('\n')
    const composed =
      /^(nav|theme|shortcuts|briefing|memory|power|tool|speech|figure|topic)\.|^trigger\.\w+_text$/
    expect(keys.filter((key) => !composed.test(key) && !sources.includes(`'${key}'`))).toEqual([])
  })

  it('fills the blanks', () => {
    expect(t('chat.results', { count: 3 })).toBe('3 sonuç')
    setLanguage('en')
    expect(t('chat.results', { count: 3 })).toBe('3 results')
  })
})

describe('dates and numbers', () => {
  it('reads SQLite times as UTC and leaves other dates alone', () => {
    expect(parseDate('2026-12-25 07:00:00').toISOString()).toBe('2026-12-25T07:00:00.000Z')
    expect(parseDate('2026-12-25T10:00:00+03:00').toISOString()).toBe('2026-12-25T07:00:00.000Z')
  })

  it('counts calendar days, not 24 hours', () => {
    vi.useFakeTimers({ now: new Date(2026, 11, 25, 0, 30) })
    expect(daysFromToday(new Date(2026, 11, 24, 23, 50))).toBe(-1)
    expect(daysFromToday(new Date(2026, 11, 26, 23, 50))).toBe(1)
  })

  it('writes sizes and percentages the way the language does', () => {
    expect(formatPercent(68)).toBe('%68')
    expect(formatBytes(1536 * 1024 ** 2)).toBe('1,5 GB')
    expect(formatBytes(0)).toBe('0 B')
    setLanguage('en')
    expect(formatPercent(68)).toBe('68%')
  })
})
