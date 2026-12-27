/** Sound in and out for live conversations, as raw 16-bit samples. */

export const INPUT_RATE = 16_000
const OUTPUT_RATE = 24_000

export const bytesToBase64 = (bytes: Uint8Array) => {
  let binary = ''
  const chunkSize = 0x8000
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize))
  }
  return btoa(binary)
}

export const base64ToBytes = (value: string) =>
  Uint8Array.from(atob(value), (character) => character.charCodeAt(0))

export const resample = (input: Float32Array, sourceRate: number, targetRate: number) => {
  if (sourceRate === targetRate) return input
  const ratio = sourceRate / targetRate
  const output = new Float32Array(Math.max(1, Math.round(input.length / ratio)))
  for (let index = 0; index < output.length; index += 1) {
    const position = index * ratio
    const lower = Math.min(Math.floor(position), input.length - 1)
    const upper = Math.min(lower + 1, input.length - 1)
    output[index] = input[lower] + (input[upper] - input[lower]) * (position - lower)
  }
  return output
}

export const floatToPcm16 = (input: Float32Array) => {
  const view = new DataView(new ArrayBuffer(input.length * 2))
  input.forEach((sample, index) => {
    const bounded = Math.max(-1, Math.min(1, sample))
    view.setInt16(index * 2, bounded < 0 ? bounded * 0x8000 : bounded * 0x7fff, true)
  })
  return new Uint8Array(view.buffer)
}

/** Plays answer pieces without gaps and can be silenced at once. */
export class Speaker {
  private context: AudioContext | null = null
  private nextStart = 0
  private sources = new Set<AudioBufferSourceNode>()
  private queue: Promise<void> = Promise.resolve()
  private generation = 0

  play(base64: string) {
    const generation = this.generation
    this.queue = this.queue
      .then(() => (generation === this.generation ? this.schedule(base64) : undefined))
      .catch(() => undefined)
  }

  private async schedule(base64: string) {
    this.context ??= new AudioContext({ sampleRate: OUTPUT_RATE })
    if (this.context.state === 'suspended') await this.context.resume()
    const bytes = base64ToBytes(base64)
    const samples = new Int16Array(bytes.buffer, 0, Math.floor(bytes.byteLength / 2))
    const buffer = this.context.createBuffer(1, samples.length, OUTPUT_RATE)
    buffer.getChannelData(0).set(Float32Array.from(samples, (sample) => sample / 0x8000))

    const source = this.context.createBufferSource()
    source.buffer = buffer
    source.connect(this.context.destination)
    source.onended = () => this.sources.delete(source)
    const startAt = Math.max(this.context.currentTime + 0.02, this.nextStart)
    source.start(startAt)
    this.nextStart = startAt + buffer.duration
    this.sources.add(source)
  }

  silence() {
    this.generation += 1
    for (const source of this.sources) source.stop()
    this.sources.clear()
    this.nextStart = 0
  }

  async close() {
    this.silence()
    const { context } = this
    this.context = null
    if (context && context.state !== 'closed') await context.close()
  }
}

export class Microphone {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null

  get open() {
    return this.stream !== null
  }

  /** `natural` keeps the short, sharp sounds that cleaning up a voice would remove. */
  async start(onSound: (samples: Float32Array, rate: number) => void, { natural = false } = {}) {
    if (this.stream) return
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: !natural,
        noiseSuppression: !natural,
        autoGainControl: !natural,
      },
      video: false,
    })
    const context = natural ? new AudioContext() : new AudioContext({ sampleRate: INPUT_RATE })
    const processor = context.createScriptProcessor(2048, 1, 1)
    processor.onaudioprocess = (event) => {
      if (this.stream !== stream) return
      onSound(event.inputBuffer.getChannelData(0), context.sampleRate)
    }
    // The processor only runs while connected, so it goes to a silent output.
    const silent = context.createGain()
    silent.gain.value = 0
    context.createMediaStreamSource(stream).connect(processor)
    processor.connect(silent)
    silent.connect(context.destination)
    this.stream = stream
    this.context = context
  }

  async stop() {
    const { stream, context } = this
    this.stream = null
    this.context = null
    stream?.getTracks().forEach((track) => track.stop())
    if (context && context.state !== 'closed') await context.close()
  }
}
