import { afterEach, describe as group, expect, it } from 'vitest'

import { describe, fits, forgetCall, isCall, Listener, loadCall, saveCall } from './call'
import { sayVowels } from '../../test/voice'
import type { Shape } from './voiceprint'

const RATE = 16_000
const HEY_HOOLO = ['e', 'i', 'u', 'o'] as const

const listen = (sound: Float32Array, rate = RATE) => {
  const said: Shape[] = []
  const listener = new Listener(rate, (samples) => said.push(describe(samples)))
  for (let start = 0; start < sound.length; start += 2_048)
    listener.push(sound.subarray(start, start + 2_048))
  return said
}
const once = (vowels: readonly ('a' | 'e' | 'i' | 'o' | 'u')[], options = {}) =>
  listen(sayVowels(vowels, { rate: RATE, ...options }))[0]

afterEach(forgetCall)

group('the call', () => {
  it('is recognised whatever its speed, pitch and loudness', () => {
    const taught = [
      once(HEY_HOOLO),
      once(HEY_HOOLO, { seconds: 0.85 }),
      once(HEY_HOOLO, { pitch: 135 }),
    ]
    expect(fits(taught[2], taught.slice(0, 2))).toBe(true)
    for (const options of [{ seconds: 0.6 }, { pitch: 105 }, { loudness: 0.04 }, { noise: 0.002 }])
      expect(isCall(once(HEY_HOOLO, options), taught, 'medium')).toBe(true)
    // Most microphones deliver more samples.
    expect(
      isCall(listen(sayVowels(HEY_HOOLO, { rate: 48_000 }), 48_000)[0], taught, 'medium'),
    ).toBe(true)
    for (const other of [
      ['a', 'a', 'o', 'e'],
      ['u', 'o', 'e', 'i'],
      ['o', 'a'],
    ] as const) {
      expect(isCall(once(other), taught, 'high')).toBe(false)
      expect(fits(once(other), taught.slice(0, 1))).toBe(false)
    }
    expect(isCall(once(HEY_HOOLO), [], 'high')).toBe(false)
  }, 20_000) // Much counting: a busy computer needs longer than usual.

  it('is only looked for between two pauses', () => {
    expect(listen(new Float32Array(RATE * 3))).toEqual([])
    expect(listen(sayVowels(['a'], { rate: RATE, seconds: 0.12 }))).toEqual([])
    expect(
      listen(sayVowels([...HEY_HOOLO, ...HEY_HOOLO, ...HEY_HOOLO], { rate: RATE, seconds: 2.6 })),
    ).toEqual([])
    // A fan that starts belongs to the room after a while, and the call is heard over it.
    const fan = Float32Array.from(
      { length: RATE * 9 },
      (_, index) => 0.012 * Math.sin(index * 0.9) * Math.sin(index * 0.013),
    )
    const call = sayVowels(HEY_HOOLO, { rate: RATE })
    call.forEach((value, index) => {
      fan[RATE * 7 - RATE * 0.8 + index] += value
    })
    expect(listen(Float32Array.from([...new Float32Array(RATE), ...fan]))).toHaveLength(1)
    const twice = [sayVowels(HEY_HOOLO, { rate: RATE }), sayVowels(['o', 'a'], { rate: RATE })]
    expect(listen(Float32Array.from([...twice[0], ...twice[1]]))).toHaveLength(2)
  })

  it('is kept as numbers, and a damaged store counts as nothing', () => {
    const shape = once(HEY_HOOLO)
    saveCall([shape, shape, shape])
    expect(isCall(shape, loadCall(), 'low')).toBe(true)
    forgetCall()
    expect(loadCall()).toEqual([])
    localStorage.setItem('hoolo.call.v1', '{')
    expect(loadCall()).toEqual([])
  })
})
