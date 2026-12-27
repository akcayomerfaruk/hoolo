import { beforeEach, expect, it, vi } from 'vitest'

import { client } from '../../core/client'
import type { GeneralSettings } from '../../core/types'
import { currentLanguage } from '../../i18n'
import { settingsStore, updateGeneral } from './store'

type Answer = { resolve: (value: unknown) => void; reject: (error: Error) => void }
let answers: Answer[]
const general = (language: 'tr' | 'en') => ({ language }) as GeneralSettings

beforeEach(() => {
  answers = []
  vi.restoreAllMocks()
  vi.spyOn(client, 'request').mockImplementation(
    () =>
      new Promise<never>((resolve, reject) =>
        answers.push({ resolve: resolve as Answer['resolve'], reject }),
      ),
  )
  settingsStore.set({ general: general('tr') })
})

it('shows a new language before the backend has answered', async () => {
  const saving = updateGeneral({ language: 'en' })
  expect(currentLanguage()).toBe('en')
  expect(settingsStore.get().general?.language).toBe('en')
  answers[0].resolve({ general: general('en') })
  await expect(saving).resolves.toBe(true)
})

it('keeps the last choice when an older answer comes late', async () => {
  const first = updateGeneral({ language: 'en' })
  const second = updateGeneral({ language: 'tr' })
  answers[0].resolve({ general: general('en') })
  await first
  expect(currentLanguage()).toBe('tr')
  answers[1].resolve({ general: general('tr') })
  await second
  expect(currentLanguage()).toBe('tr')
})

it('goes back when the language could not be saved', async () => {
  settingsStore.set({ general: general('tr') })
  const saving = updateGeneral({ language: 'en' })
  answers[0].reject(new Error('no'))
  await expect(saving).resolves.toBeUndefined()
  expect(currentLanguage()).toBe('tr')
})
