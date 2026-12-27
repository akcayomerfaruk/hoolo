import { describe, expect, it } from 'vitest'

import { SnapDetector } from './snap'
import type { SnapMode, SnapSensitivity } from './snap'

const RATE = 48_000

/** The same "random" numbers in every run. */
const random = (seed: number) => () => {
  seed = (seed * 1_664_525 + 1_013_904_223) % 4_294_967_296
  return seed / 2_147_483_648 - 1
}

const seconds = (length: number, noise = 0.001, seed = 1) => {
  const next = random(seed)
  return Float32Array.from({ length: Math.round(length * RATE) }, () => next() * noise)
}

type Sound = (time: number) => number

const add = (target: Float32Array, at: number, length: number, sound: Sound) => {
  const start = Math.round(at * RATE)
  for (let index = 0; index < length * RATE && start + index < target.length; index += 1)
    target[start + index] += sound(index / RATE)
  return target
}

const noise = random(7)
const tone = (frequency: number, time: number) => Math.sin(2 * Math.PI * frequency * time)

/** A crack with a little echo of the room. */
const snap =
  (level = 0.4): Sound =>
  (time) =>
    level *
    (Math.exp(-time / 0.006) * (tone(2_300, time) + 0.6 * tone(3_500, time) + 0.5 * noise()) +
      0.03 * Math.exp(-time / 0.06) * noise())
const clap =
  (level = 0.5): Sound =>
  (time) =>
    level * Math.exp(-time / 0.009) * (0.8 * noise() + tone(1_700, time) + 0.5 * tone(2_600, time))
const knock =
  (level = 0.6): Sound =>
  (time) =>
    level * Math.exp(-time / 0.03) * (tone(140, time) + 0.4 * tone(320, time) + 0.1 * noise())
const key =
  (level = 0.06): Sound =>
  (time) =>
    level * Math.exp(-time / 0.004) * noise()
const vowel =
  (level = 0.3): Sound =>
  (time) =>
    level *
    [1, 2, 3, 4, 5, 6, 12, 18].reduce(
      (sum, harmonic) => sum + tone(130 * harmonic, time) / harmonic,
      0,
    )

const count = (
  sound: Float32Array,
  mode: SnapMode = 'single',
  sensitivity: SnapSensitivity = 'medium',
) => {
  let found = 0
  const detector = new SnapDetector(RATE, mode, sensitivity, () => {
    found += 1
  })
  // Sound arrives in pieces that do not match the hops.
  for (let start = 0; start < sound.length; start += 1_024)
    detector.push(sound.subarray(start, start + 1_024))
  return found
}

describe('snaps', () => {
  it('hears one snap or clap, also in a noisy room', () => {
    expect(count(add(seconds(2), 0.8, 0.4, snap()))).toBe(1)
    expect(count(add(seconds(2), 0.8, 0.4, clap()))).toBe(1)
    expect(count(add(seconds(2, 0.012), 0.8, 0.4, snap(0.3)))).toBe(1)
  })

  it('wants exactly two when asked for two', () => {
    const twice = (gap: number) =>
      add(add(seconds(3), 0.8, 0.4, snap()), 0.8 + gap, 0.4, snap(0.25))
    expect(count(twice(0.3), 'double')).toBe(1)
    expect(count(twice(0.6), 'double')).toBe(1)
    expect(count(twice(1.4), 'double')).toBe(0)
    expect(count(add(seconds(3), 0.8, 0.4, snap()), 'double')).toBe(0)
    const applause = seconds(4)
    for (let at = 0.6; at < 3; at += 0.28) add(applause, at, 0.2, clap())
    expect(count(applause, 'double')).toBe(0)
    expect(count(applause)).toBe(0)
  })

  it('ignores a knock, a loud keyboard, a voice and music', () => {
    expect(count(add(seconds(2), 0.8, 0.4, knock()), 'single', 'high')).toBe(0)
    const typing = seconds(4)
    for (let at = 0.5; at < 3.5; at += 0.17) add(typing, at, 0.1, key(0.15))
    expect(count(typing, 'single', 'high')).toBe(0)
    // A hard "t" or "k" is a crack followed by a vowel.
    const speech = seconds(3)
    for (const at of [0.6, 1.3, 2]) {
      add(speech, at, 0.05, key(0.3))
      add(speech, at + 0.03, 0.3, vowel())
    }
    expect(count(speech, 'single', 'high')).toBe(0)
    const music = add(seconds(4), 0, 4, (time) => 0.2 * (tone(440, time) + tone(1_760, time)))
    for (let at = 0.5; at < 3.5; at += 0.5) add(music, at, 0.1, snap(0.3))
    expect(count(music)).toBe(0)
  })

  it('is less easily woken when set to low', () => {
    const soft = add(seconds(2), 0.8, 0.4, snap(0.06))
    expect(count(soft, 'single', 'high')).toBe(1)
    expect(count(soft, 'single', 'low')).toBe(0)
  })
})
