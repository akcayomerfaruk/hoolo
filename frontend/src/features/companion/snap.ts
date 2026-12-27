/** Hears finger snaps and claps in raw sound. Nothing is stored and nothing leaves the computer. */

export type SnapMode = 'single' | 'double'
export type SnapSensitivity = 'low' | 'medium' | 'high'

const HOP_SECONDS = 0.004
const hops = (milliseconds: number) => Math.round(milliseconds / 1000 / HOP_SECONDS)

/** How long a sound is watched before it is judged. */
const WATCHED = hops(120)
const QUIET_BEFORE = hops(240)
/** After the last snap nothing may follow: typing, applause and music go on. */
const QUIET_AFTER = hops(280)
const SHORTEST_GAP = hops(110)
const LONGEST_GAP = hops(750)
/** Several small sounds shortly before mean typing, clicking or a ticking clock. */
const BUSY_WITHIN = hops(1_300)
const BUSY_SOUNDS = 2

/** The softest snap that counts, and how far it stands out from the room. */
const LEVELS: Record<SnapSensitivity, { level: number; ratio: number }> = {
  low: { level: 0.05, ratio: 9 },
  medium: { level: 0.02, ratio: 6 },
  high: { level: 0.008, ratio: 4 },
}

/** Second-order filter; the coefficients follow the well-known audio cookbook. */
class Filter {
  private x1 = 0
  private x2 = 0
  private y1 = 0
  private y2 = 0
  private readonly b: [number, number, number]
  private readonly a: [number, number]

  constructor(kind: 'high' | 'band', frequency: number, rate: number, quality = 0.707) {
    const omega = (2 * Math.PI * Math.min(frequency, rate * 0.45)) / rate
    const alpha = Math.sin(omega) / (2 * quality)
    const cos = Math.cos(omega)
    const a0 = 1 + alpha
    this.b =
      kind === 'high'
        ? [(1 + cos) / 2 / a0, -(1 + cos) / a0, (1 + cos) / 2 / a0]
        : [alpha / a0, 0, -alpha / a0]
    this.a = [(-2 * cos) / a0, (1 - alpha) / a0]
  }

  next(x: number) {
    const y =
      this.b[0] * x +
      this.b[1] * this.x1 +
      this.b[2] * this.x2 -
      this.a[0] * this.y1 -
      this.a[1] * this.y2
    this.x2 = this.x1
    this.x1 = x
    this.y2 = this.y1
    this.y1 = y
    return y
  }
}

/** Loudness of one hop: everything, above 1.2 kHz, and around 2.5 kHz where snaps and claps ring. */
type Hop = { all: number; high: number; ring: number }

const mean = (items: Hop[], part: keyof Hop) =>
  items.reduce((sum, hop) => sum + hop[part], 0) / Math.max(1, items.length)

/** A sharp crack that is gone at once, without the low tones of a knock or a voice. */
export const isCrack = (before: Hop[], sound: Hop[]) => {
  const peak = Math.max(...sound.map((hop) => hop.high))
  const loudest = sound.findIndex((hop) => hop.high === peak)
  const attack = sound.slice(0, loudest + hops(16))
  const tail = sound.slice(hops(64))
  const longest = sound.filter((hop) => hop.high > peak * 0.32).length
  return (
    loudest <= hops(12) &&
    longest <= hops(36) &&
    mean(before, 'all') < peak * 0.16 &&
    mean(tail, 'high') < peak * 0.14 &&
    mean(tail, 'all') < peak * 0.2 &&
    mean(attack, 'high') > mean(attack, 'all') * 0.62 &&
    mean(attack, 'ring') > mean(attack, 'high') * 0.3
  )
}

export class SnapDetector {
  private readonly size: number
  private readonly high: Filter
  private readonly ring: Filter
  private sums = [0, 0, 0]
  private filled = 0
  private recent: Hop[] = []
  private floor = 0
  private heard = 0
  private sound: Hop[] | null = null
  private before: Hop[] = []
  /** Hop numbers and strength of the cracks that may belong together. */
  private cracks: Array<{ at: number; peak: number }> = []
  private blockedUntil = 0
  /** When something began to sound, however softly. */
  private starts: number[] = []
  private loudBefore = false

  private readonly mode: SnapMode
  private readonly sensitivity: SnapSensitivity
  private readonly onSnap: () => void
  private readonly onCrack: () => void

  /** `onCrack` hears of every single crack, for trying it out in the settings. */
  constructor(
    rate: number,
    mode: SnapMode,
    sensitivity: SnapSensitivity,
    onSnap: () => void,
    onCrack: () => void = () => undefined,
  ) {
    this.mode = mode
    this.sensitivity = sensitivity
    this.onSnap = onSnap
    this.onCrack = onCrack
    this.size = Math.round(rate * HOP_SECONDS)
    this.high = new Filter('high', 1_200, rate)
    this.ring = new Filter('band', 2_500, rate, 0.8)
  }

  push(samples: Float32Array) {
    for (const sample of samples) {
      const high = this.high.next(sample)
      const ring = this.ring.next(sample)
      this.sums[0] += sample * sample
      this.sums[1] += high * high
      this.sums[2] += ring * ring
      this.filled += 1
      if (this.filled < this.size) continue
      const [all, highSum, ringSum] = this.sums.map((sum) => Math.sqrt(sum / this.size))
      this.sums = [0, 0, 0]
      this.filled = 0
      this.listen({ all, high: highSum, ring: ringSum })
    }
  }

  private listen(hop: Hop) {
    this.heard += 1
    const { level, ratio } = LEVELS[this.sensitivity]
    const isLoud = this.heard > hops(60) && hop.high > Math.max(level * 0.2, this.floor * 3)
    if (isLoud && !this.loudBefore)
      this.starts = [
        ...this.starts.filter((at) => this.heard - at < BUSY_WITHIN + WATCHED),
        this.heard,
      ]
    this.loudBefore = isLoud
    if (this.sound) {
      this.sound.push(hop)
      if (this.sound.length >= WATCHED) this.judge(this.sound)
    } else if (this.heard > QUIET_BEFORE && hop.high > Math.max(level, this.floor * ratio)) {
      this.before = this.recent.slice(0, -1)
      // The hop before may already hold the first half of the crack.
      this.sound = [...this.recent.slice(-1), hop]
    } else {
      // The room: follows quickly when it gets quieter, slowly when it gets louder.
      const speed = this.heard <= QUIET_BEFORE ? 0.15 : hop.high < this.floor ? 0.05 : 0.008
      this.floor += (hop.high - this.floor) * speed
      this.recent = [...this.recent, hop].slice(-QUIET_BEFORE)
    }
    this.decide()
  }

  private judge(sound: Hop[]) {
    const at = this.heard - sound.length
    const peak = Math.max(...sound.map((hop) => hop.high))
    const previous = this.cracks.at(-1)
    // The echo of the first snap is allowed before the second one.
    const before =
      previous && at - previous.at < QUIET_BEFORE ? this.before.slice(-hops(40)) : this.before
    const busy =
      !previous &&
      this.starts.filter((start) => start < at - 1 && at - start < BUSY_WITHIN).length >=
        BUSY_SOUNDS
    if (!busy && isCrack(before, sound)) {
      this.cracks.push({ at, peak })
      this.onCrack()
    } else {
      // Something else is going on, for example talking or music.
      this.cracks = []
      this.blockedUntil = this.heard + QUIET_AFTER
    }
    this.recent = [...this.recent, ...sound].slice(-QUIET_BEFORE)
    this.sound = null
  }

  private decide() {
    const last = this.cracks.at(-1)
    if (!last || this.sound || this.heard - last.at < WATCHED + QUIET_AFTER) return
    const { cracks } = this
    const wanted = this.mode === 'double' ? 2 : 1
    const gap = last.at - cracks[0].at
    if (wanted === 2 && cracks.length === 1 && this.heard - last.at < LONGEST_GAP) return
    this.cracks = []
    if (cracks.length !== wanted || last.at < this.blockedUntil) return
    if (wanted === 2) {
      const [quieter, louder] = [cracks[0].peak, last.peak].sort((a, b) => a - b)
      if (gap < SHORTEST_GAP || gap > LONGEST_GAP || louder > quieter * 5) return
    }
    this.onSnap()
  }
}
