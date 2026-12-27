/** A very simple voice: a buzz with the two strongest tones of each vowel, gliding from one to the next. */
const VOWELS = {
  a: [800, 1_250],
  e: [450, 2_000],
  i: [280, 2_400],
  o: [480, 850],
  u: [310, 720],
} as const

type Options = { rate: number; seconds?: number; pitch?: number; loudness?: number; noise?: number }

/** With 0.8 seconds of an almost silent room before and after. */
export const sayVowels = (
  vowels: readonly (keyof typeof VOWELS)[],
  { rate, seconds = 0.72, pitch = 120, loudness = 0.25, noise = 0.0004 }: Options,
) => {
  const silence = Math.round(rate * 0.8)
  const spoken = Math.round(rate * seconds)
  let seed = 11
  const random = () => {
    seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648
    return seed / 2_147_483_648 - 0.5
  }
  const sound = Float32Array.from({ length: spoken + 2 * silence }, () => random() * 2 * noise)
  for (let index = 0; index < spoken; index += 1) {
    const place = (index / spoken) * (vowels.length - 1)
    const [from, to] = [
      VOWELS[vowels[Math.floor(place)]],
      VOWELS[vowels[Math.min(vowels.length - 1, Math.floor(place) + 1)]],
    ]
    const tones = from.map((tone, part) => tone + (to[part] - tone) * (place % 1))
    let value = 0
    for (let harmonic = pitch; harmonic < 3_600; harmonic += pitch) {
      const strength = tones.reduce(
        (sum, tone, part) => sum + (part ? 0.6 : 1) / (1 + ((harmonic - tone) / 90) ** 2),
        0.004,
      )
      value += strength * Math.sin((2 * Math.PI * harmonic * index) / rate)
    }
    const edge = Math.min(1, index / (rate * 0.03), (spoken - index) / (rate * 0.03))
    sound[silence + index] += value * edge * loudness * 0.4
  }
  return sound
}
