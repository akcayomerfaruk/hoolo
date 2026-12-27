import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { Recording } from '../../core/types'
import { t } from '../../i18n'
import { attempt, errorText, toast } from '../../ui/feedback'
import { bytesToBase64, floatToPcm16, INPUT_RATE } from '../live/audio'

const PIECE_SECONDS = 4

type RecordingState = {
  /** `idle` also while the text of the last one is still being written. */
  phase: 'idle' | 'starting' | 'recording'
  startedAt: number
  current: Recording | null
  /** What came out of the last recording, until the user has seen it. */
  result: { recording: Recording; tasks: string[] } | null
}

export const recordingStore = createStore<RecordingState>({
  phase: 'idle',
  startedAt: 0,
  current: null,
  result: null,
})
const { get, set } = recordingStore

export const isWritingDown = (state: RecordingState) =>
  state.phase === 'idle' && state.current !== null

/** Microphone and, if wanted, everything this computer plays, as one stream of numbers. */
class Sound {
  private streams: MediaStream[] = []
  private context: AudioContext | null = null

  async open(withComputer: boolean, onSound: (samples: Float32Array) => void, onLost: () => void) {
    try {
      // The other side is recorded from the computer itself, so it must not come in twice through the microphone.
      this.streams.push(
        await navigator.mediaDevices.getUserMedia({
          audio: {
            channelCount: 1,
            echoCancellation: withComputer,
            noiseSuppression: true,
            autoGainControl: true,
          },
        }),
      )
      if (withComputer) {
        // The picture that comes with it is Hoolo's own window and is thrown away at once.
        const computer = await navigator.mediaDevices.getDisplayMedia({
          audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
          video: true,
        })
        computer.getVideoTracks().forEach((track) => track.stop())
        this.streams.push(computer)
        if (!computer.getAudioTracks().length) throw new Error(t('recording.no_computer_sound'))
      }
      this.context = new AudioContext({ sampleRate: INPUT_RATE })
      const processor = this.context.createScriptProcessor(4096, 1, 1)
      processor.onaudioprocess = (event) => onSound(event.inputBuffer.getChannelData(0))
      for (const stream of this.streams)
        this.context.createMediaStreamSource(stream).connect(processor)
      // The processor only runs while connected, so it goes to a silent output.
      const silent = this.context.createGain()
      silent.gain.value = 0
      processor.connect(silent)
      silent.connect(this.context.destination)
      this.streams[0].getAudioTracks()[0]?.addEventListener('ended', onLost)
    } catch (error) {
      await this.close()
      throw error
    }
  }

  async close() {
    const { context, streams } = this
    this.context = null
    this.streams = []
    streams.forEach((stream) => stream.getTracks().forEach((track) => track.stop()))
    if (context && context.state !== 'closed') await context.close()
  }
}

const sound = new Sound()
let pieces: Float32Array[] = []
let waiting = 0
let sending: Promise<unknown> = Promise.resolve()

const sendPiece = () => {
  const { current } = get()
  if (!current || !waiting) return
  const samples = new Float32Array(waiting)
  let at = 0
  for (const piece of pieces) {
    samples.set(piece, at)
    at += piece.length
  }
  pieces = []
  waiting = 0
  const data = bytesToBase64(floatToPcm16(samples))
  sending = sending
    .then(() =>
      client.request<{ recording: Recording }>('recording.sound', {
        recording_id: current.id,
        sound: data,
      }),
    )
    .then(({ recording }) => {
      // The longest time is reached, or the note was deleted.
      if (recording.state !== 'recording') void stopRecording()
    })
    .catch(() => undefined)
}

const onSound = (samples: Float32Array) => {
  if (get().phase !== 'recording') return
  pieces.push(samples.slice())
  waiting += samples.length
  if (waiting >= PIECE_SECONDS * INPUT_RATE) sendPiece()
}

const lost = () => {
  if (get().phase !== 'recording') return
  toast('error', t('recording.lost'))
  void stopRecording()
}

export const startRecording = async (title: string, withComputer: boolean) => {
  if (get().phase !== 'idle' || get().current) return false
  set({ phase: 'starting', result: null })
  pieces = []
  waiting = 0
  try {
    const { recording } = await client.request<{ recording: Recording }>(
      'recording.start',
      { title },
      { timeoutMs: 60_000 },
    )
    set({ current: recording })
    await sound.open(withComputer, onSound, lost)
    set({ phase: 'recording', startedAt: Date.now() })
    return true
  } catch (error) {
    const { current } = get()
    const noMicrophone = error instanceof DOMException
    toast('error', noMicrophone ? t('live.no_microphone') : errorText(error))
    set({ phase: 'idle' })
    if (current)
      void client.request('recording.stop', { recording_id: current.id }).catch(() => undefined)
    return false
  }
}

/** The rest is written down in the background; `recording.done` tells when it is ready. */
export const stopRecording = () =>
  attempt(async () => {
    const { current, phase } = get()
    if (!current || phase !== 'recording') return
    sendPiece()
    set({ phase: 'idle' })
    await sound.close()
    await sending
    await client.request('recording.stop', { recording_id: current.id }).catch(() => undefined)
  })

export const forgetResult = () => set({ result: null })

export const connectRecording = () => {
  const stops = [
    client.on('recording.changed', (payload) => {
      const recording = payload.recording as Recording
      if (get().current?.id === recording.id) set({ current: recording })
    }),
    client.on('recording.done', (payload) => {
      const recording = payload.recording as Recording
      if (get().current?.id !== recording.id) return
      if (get().phase === 'recording') void sound.close()
      set({ phase: 'idle', current: null, result: { recording, tasks: payload.tasks as string[] } })
      window.hooloDesktop?.notify(t('recording.ready'), recording.title)
    }),
    // The service was restarted: what was not written down yet is gone.
    client.status.subscribe(() => {
      if (client.status.get().value === 'online' || !get().current) return
      void sound.close()
      set({ phase: 'idle', current: null })
      toast('error', t('recording.interrupted'))
    }),
  ]
  return () => {
    stops.forEach((stop) => stop())
    void sound.close()
  }
}
