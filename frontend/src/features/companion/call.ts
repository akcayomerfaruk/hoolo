/** Waits for the user's own call, such as "Hey Hoolo". Nothing leaves the computer and no sound is kept. */
import { distance, loudnessOf, RATE, shapeOf } from './voiceprint'
import type { Shape } from './voiceprint'

export type CallSensitivity = 'low' | 'medium' | 'high'

const HOP = 160
const hops = (milliseconds: number) => Math.round((milliseconds / 1000) * (RATE / HOP))

const SHORTEST = hops(300)
const LONGEST = hops(1_800)
/** After the call the user waits for an answer; in a conversation the words go on. */
const QUIET_AFTER = hops(320)
/** A fan or an engine: from here on it belongs to the room. */
const ENDLESS = hops(5_000)
const MARGIN = hops(30)
const SOFTEST = 0.003
const OVER_ROOM = 3
/** Beginning and end are where the voice reaches this part of its full strength. */
const PART_OF_LOUD = 0.12

/** How different a call may be from the ones that were taught. */
const LIMITS: Record<CallSensitivity, number> = { low: 0.065, medium: 0.085, high: 0.11 }
/** Taught calls that differ more than this are probably not the same words. */
const SAME = 0.16
export const CALLS_TO_TEACH = 3

const strength = (samples: Float32Array, start: number, length: number) => {
  let sum = 0
  for (let index = start; index < start + length; index += 1) sum += samples[index] ** 2
  return Math.sqrt(sum / length)
}

/** Without the silence, the breath and the echo around it. */
export const trim = (samples: Float32Array) => {
  const levels = Array.from({ length: Math.floor(samples.length / HOP) }, (_, index) =>
    strength(samples, index * HOP, HOP),
  )
  const sorted = [...levels].sort((a, b) => a - b)
  const at = (part: number) => sorted[Math.floor(sorted.length * part)] ?? 0
  const limit = Math.max(at(0.9) * PART_OF_LOUD, at(0.1) * 2)
  const first = levels.findIndex((level) => level > limit)
  const last = levels.findLastIndex((level) => level > limit)
  return first < 0
    ? samples.subarray(0, 0)
    : samples.subarray(Math.max(0, first - MARGIN) * HOP, (last + 1 + MARGIN) * HOP)
}

/** Averages neighbouring samples down to 16 kHz, across the borders of the pieces that arrive. */
class Thinner {
  private sum = 0
  private count = 0
  private position = 0
  private readonly step: number

  constructor(rate: number) {
    this.step = RATE / rate
  }

  next(sample: number): number | null {
    this.sum += sample
    this.count += 1
    this.position += this.step
    if (this.position < 1) return null
    this.position -= 1
    const value = this.sum / this.count
    this.sum = 0
    this.count = 0
    return value
  }
}

/** Cuts the sound into the separate things that were said. */
export class Listener {
  private readonly thinner: Thinner
  private readonly onSaid: (samples: Float32Array) => void
  private hop = new Float32Array(HOP)
  private filled = 0
  private heard = 0
  private room = 0
  private quiet = 0
  /** How long something has been going on. */
  private since = 0
  private recent: Float32Array[] = []
  private said: Float32Array[] | null = null

  constructor(rate: number, onSaid: (samples: Float32Array) => void) {
    this.thinner = new Thinner(rate)
    this.onSaid = onSaid
  }

  push(samples: Float32Array) {
    for (const sample of samples) {
      const value = this.thinner.next(sample)
      if (value === null) continue
      this.hop[this.filled] = value
      this.filled += 1
      if (this.filled < HOP) continue
      this.listen(this.hop)
      this.hop = new Float32Array(HOP)
      this.filled = 0
    }
  }

  private listen(hop: Float32Array) {
    const level = strength(hop, 0, HOP)
    this.heard += 1
    const isVoice = this.heard > hops(300) && level > Math.max(SOFTEST, this.room * OVER_ROOM)
    this.since = this.said ? this.since + 1 : 0
    // The room: follows quickly when it gets quieter, slowly when it gets louder, and not a voice. What never ends is no voice.
    if (!this.said || this.since > ENDLESS)
      this.room +=
        (level - this.room) * (this.heard <= hops(300) ? 0.1 : level < this.room ? 0.05 : 0.004)
    this.quiet = isVoice ? 0 : this.quiet + 1
    if (this.said) {
      // Of a long speech only the end is waited for.
      if (this.said.length <= LONGEST + QUIET_AFTER) this.said.push(hop)
      if (this.quiet < QUIET_AFTER) return
      const { said } = this
      this.said = null
      this.recent = []
      const length = said.length - QUIET_AFTER
      if (length < SHORTEST || length > LONGEST) return
      const samples = new Float32Array(said.length * HOP)
      said.forEach((piece, index) => samples.set(piece, index * HOP))
      this.onSaid(samples)
      return
    }
    this.recent = [...this.recent, hop].slice(-hops(80))
    if (isVoice) this.said = this.recent
  }
}

export const describe = (samples: Float32Array): Shape => shapeOf(loudnessOf(trim(samples)))

/** Compared with the two taught calls that are nearest, so that one odd example does no harm. */
export const isCall = (heard: Shape, taught: Shape[], sensitivity: CallSensitivity) => {
  const [first = Infinity, second = Infinity] = taught
    .map((model) => distance(model, heard))
    .sort((a, b) => a - b)
  return (first + second) / 2 < LIMITS[sensitivity]
}

/** Whether another example fits the ones before. */
export const fits = (heard: Shape, taught: Shape[]) =>
  heard.length >= SHORTEST && taught.every((model) => distance(model, heard) < SAME)

const STORAGE_KEY = 'hoolo.call.v1'

export const loadCall = (): Shape[] => {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]')
    return Array.isArray(stored) && stored.length === CALLS_TO_TEACH ? (stored as Shape[]) : []
  } catch {
    return []
  }
}

export const saveCall = (taught: Shape[]) =>
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify(
      taught.map((shape) =>
        shape.map((frame) => frame.map((value) => Math.round(value * 1_000) / 1_000)),
      ),
    ),
  )

export const forgetCall = () => localStorage.removeItem(STORAGE_KEY)
