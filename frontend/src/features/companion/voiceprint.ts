/** Recognises one short call, such as "Hey Hoolo", by how the user said it before. Works on this computer only; no sound is kept, only the shape of it. */

export const RATE = 16_000
const FRAME = 400
const HOP = 160
const SIZE = 512
const FILTERS = 26
const FEATURES = 12
const PRE_EMPHASIS = 0.97

/** For every 10 ms how loud each part of the voice is. */
export type Loudness = Float64Array[]
/** The same as directions, independent of loudness, room and microphone. */
export type Shape = number[][]

/** What is this much softer than the loudest part is treated as silence, so that noise changes little. */
const SILENCE = 10 ** -2.5

const mel = (hertz: number) => 2595 * Math.log10(1 + hertz / 700)
const hertz = (value: number) => 700 * (10 ** (value / 2595) - 1)

const WINDOW = Float64Array.from(
  { length: FRAME },
  (_, index) => 0.54 - 0.46 * Math.cos((2 * Math.PI * index) / (FRAME - 1)),
)
const EDGES = Array.from({ length: FILTERS + 2 }, (_, index) => {
  const [low, high] = [mel(120), mel(7_000)]
  return Math.floor(((SIZE + 1) * hertz(low + ((high - low) * index) / (FILTERS + 1))) / RATE)
})
const COSINES = Array.from({ length: FEATURES }, (_, feature) =>
  Float64Array.from({ length: FILTERS }, (_unused, filter) =>
    Math.cos((Math.PI * (feature + 1) * (filter + 0.5)) / FILTERS),
  ),
)
const TURN = Array.from({ length: SIZE / 2 }, (_, step) => [
  Math.cos((-2 * Math.PI * step) / SIZE),
  Math.sin((-2 * Math.PI * step) / SIZE),
])

/** The usual fast Fourier transform, in place. */
const transform = (real: Float64Array, imaginary: Float64Array) => {
  for (let index = 1, other = 0; index < SIZE; index += 1) {
    let bit = SIZE >> 1
    for (; other & bit; bit >>= 1) other ^= bit
    other ^= bit
    if (index < other) [real[index], real[other]] = [real[other], real[index]]
  }
  for (let length = 2; length <= SIZE; length <<= 1) {
    for (let start = 0; start < SIZE; start += length) {
      for (let step = 0; step < length / 2; step += 1) {
        const [cos, sin] = TURN[(step * SIZE) / length]
        const a = start + step
        const b = a + length / 2
        const x = real[b] * cos - imaginary[b] * sin
        const y = real[b] * sin + imaginary[b] * cos
        real[b] = real[a] - x
        imaginary[b] = imaginary[a] - y
        real[a] += x
        imaginary[a] += y
      }
    }
  }
}

const describeFrame = (samples: Float32Array, start: number) => {
  const real = new Float64Array(SIZE)
  const imaginary = new Float64Array(SIZE)
  for (let index = 0; index < FRAME; index += 1) {
    const before = start + index > 0 ? samples[start + index - 1] : 0
    real[index] = (samples[start + index] - PRE_EMPHASIS * before) * WINDOW[index]
  }
  transform(real, imaginary)
  return Float64Array.from({ length: FILTERS }, (_, filter) => {
    const [from, middle, to] = [EDGES[filter], EDGES[filter + 1], EDGES[filter + 2]]
    let sum = 0
    for (let bin = from; bin < to; bin += 1) {
      const weight =
        bin < middle
          ? (bin - from) / Math.max(1, middle - from)
          : (to - bin) / Math.max(1, to - middle)
      sum += weight * (real[bin] ** 2 + imaginary[bin] ** 2)
    }
    return sum
  })
}

/** Samples at 16 kHz. */
export const loudnessOf = (samples: Float32Array): Loudness => {
  const frames: Loudness = []
  for (let start = 0; start + FRAME <= samples.length; start += HOP)
    frames.push(describeFrame(samples, start))
  return frames
}

export const shapeOf = (loudness: Loudness): Shape => {
  if (!loudness.length) return []
  const floor = Math.max(1e-9, ...loudness.map((frame) => Math.max(...frame))) * SILENCE
  const frames = loudness.map((frame) => {
    const logs = frame.map((energy) => Math.log(energy + floor))
    return COSINES.map((row) => logs.reduce((sum, value, filter) => sum + value * row[filter], 0))
  })
  const mean = frames[0].map(
    (_, feature) => frames.reduce((sum, frame) => sum + frame[feature], 0) / frames.length,
  )
  return frames.map((frame) => {
    const centred = frame.map((value, feature) => value - mean[feature])
    const length = Math.hypot(...centred) || 1
    return centred.map((value) => value / length)
  })
}

const difference = (a: number[], b: number[]) => {
  let same = 0
  for (let index = 0; index < a.length; index += 1) same += a[index] * b[index]
  return 1 - same
}

/** How different two calls are, whatever their speed; 0 is the same, about 0.3 is something else. */
export const distance = (a: Shape, b: Shape) => {
  const ratio = a.length / Math.max(1, b.length)
  if (!a.length || ratio > 1.8 || ratio < 1 / 1.8) return Infinity
  let previous = new Float64Array(b.length).fill(Infinity)
  for (let row = 0; row < a.length; row += 1) {
    const current = new Float64Array(b.length).fill(Infinity)
    for (let column = 0; column < b.length; column += 1) {
      const best =
        row === 0 && column === 0
          ? 0
          : Math.min(
              column ? current[column - 1] : Infinity,
              previous[column],
              column ? previous[column - 1] : Infinity,
            )
      current[column] = best + difference(a[row], b[column])
    }
    previous = current
  }
  return previous[b.length - 1] / (a.length + b.length)
}
