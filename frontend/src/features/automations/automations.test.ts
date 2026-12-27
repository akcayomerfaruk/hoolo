import { describe, expect, it } from 'vitest'

import { newStep, newTrigger, problemIn, STEPS, TEMPLATES, TRIGGERS } from './catalog'
import type { AutomationDraft } from '../../core/types'

const draft = (changes: Partial<AutomationDraft> = {}): AutomationDraft => ({
  title: 'Deneme',
  trigger: { kind: 'manual' },
  steps: [{ kind: 'notify', text: 'Merhaba' }],
  enabled: true,
  ...changes,
})

describe('automations', () => {
  it('can create every trigger and step it offers', () => {
    for (const { kind } of TRIGGERS) expect(newTrigger(kind).kind).toBe(kind)
    for (const { kind } of STEPS) expect(newStep(kind).kind).toBe(kind)
  })

  it('accepts complete drafts and names what is missing in others', () => {
    expect(problemIn(draft())).toBeNull()
    expect(problemIn(draft({ title: ' ' }))).toBe('Otomasyona bir ad ver.')
    expect(problemIn(draft({ trigger: { kind: 'schedule', time: '09:00', days: [] } }))).toBe(
      'En az bir gün seç.',
    )
    expect(problemIn(draft({ trigger: { kind: 'once', at: '2020-01-01T09:00:00Z' } }))).toBe(
      'Geçmiş bir zaman seçilemez.',
    )
    expect(problemIn(draft({ trigger: { kind: 'folder', path: '', extensions: [] } }))).toBe(
      'Ne zaman çalışacağını tamamla.',
    )
    expect(problemIn(draft({ steps: [] }))).toBe('En az bir adım ekle.')
    expect(problemIn(draft({ steps: [{ kind: 'open_app', name: '' }] }))).toBe(
      '“Uygulama aç” adımını tamamla.',
    )
    expect(problemIn(draft({ steps: [{ kind: 'briefing', items: [] }] }))).toBe(
      '“Özet anlat” adımını tamamla.',
    )
  })

  it('lets the computer turn off only at the end', () => {
    const sleep = { kind: 'power', action: 'sleep' } as const
    expect(problemIn(draft({ steps: [sleep, { kind: 'notify', text: 'x' }] }))).toMatch(
      /yalnızca son adım/,
    )
    expect(problemIn(draft({ steps: [{ kind: 'power', action: 'lock' }, sleep] }))).toBeNull()
  })

  it('offers templates that work, apart from the app the user has to name', () => {
    const problems = TEMPLATES.map((template) => problemIn(template.draft()))
    expect(problems.filter(Boolean)).toEqual(['“Uygulama aç” adımını tamamla.'])
  })
})
