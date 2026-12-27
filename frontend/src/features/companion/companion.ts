import { client } from '../../core/client'
import { createStore } from '../../core/store'
import type { LiveState } from '../../core/types'
import { controlStore } from '../control/store'
import { chatStore } from '../chat/store'
import { Microphone } from '../live/audio'
import { isLive, live, liveStore } from '../live/conversation'
import { focusStore } from '../focus/store'
import { recordingStore } from '../recording/recording'
import { settingsStore } from '../settings/store'
import { mayAsk } from '../words/asking'
import { dueWords } from '../words/review'
import { wordStore } from '../words/store'
import {
  CALLS_TO_TEACH,
  describe,
  fits,
  forgetCall,
  isCall,
  Listener,
  loadCall,
  saveCall,
} from './call'
import { SnapDetector } from './snap'
import type { Shape } from './voiceprint'

/** What the corner shows about the main window, where the microphone and the conversation are. */
export type CompanionState = {
  state: LiveState
  muted: boolean
  error: string | null
  looking: boolean
  /** A meeting is being written down. */
  recording: boolean
  /** Hoolo is clicking and typing in another program. */
  controlling: boolean
  /** Whether the microphone waits for a snap or a call. */
  ear: boolean
}

const FULL_SCREEN_EVERY_MS = 3_000
const WORDS_EVERY_MS = 5 * 60_000

/** `cracks` counts single snaps, so the settings page can show that they are heard. */
type EarState = {
  open: boolean
  failed: boolean
  cracks: number
  snaps: number
  calls: number
  /** While the settings page is open, everything is only counted. */
  testing: boolean
  /** How the user's call sounds; empty while none is known. */
  taught: Shape[]
  /** The examples said so far while a new call is being taught. */
  teaching: Shape[] | null
  /** The last example did not sound like the ones before. */
  odd: boolean
}

export const earStore = createStore<EarState>({
  open: false,
  failed: false,
  cracks: 0,
  snaps: 0,
  calls: 0,
  testing: false,
  taught: loadCall(),
  teaching: null,
  odd: false,
})

export const teachCall = () => earStore.set({ teaching: [], odd: false, failed: false })
export const stopTeaching = () => earStore.set({ teaching: null, odd: false })
export const forgetTaughtCall = () => {
  forgetCall()
  earStore.set({ taught: [], calls: 0 })
}

/** Waits for a snap or a call whenever Hoolo is neither talking nor being talked to. */
class Ear {
  private microphone = new Microphone()
  private current = ''
  private locked = false
  private work: Promise<void> = Promise.resolve()

  lock(locked: boolean) {
    this.locked = locked
    this.update()
  }

  update() {
    const { desktop, general } = settingsStore.get()
    const { dictation, agentState } = chatStore.get()
    const free =
      client.status.get().value === 'online' &&
      recordingStore.get().phase === 'idle' &&
      !this.locked &&
      !isLive(liveStore.get().state) &&
      dictation === 'off' &&
      agentState !== 'LISTENING' &&
      agentState !== 'SPEAKING' &&
      general?.onboarding_completed === true
    const { teaching, taught } = earStore.get()
    const hearsSnap = desktop && desktop.snap !== 'off'
    const hearsCall = teaching !== null || (desktop?.callEnabled && taught.length > 0)
    const wanted =
      free && (hearsSnap || hearsCall)
        ? `${desktop?.snap} ${desktop?.snapSensitivity} ${Boolean(hearsCall)}`
        : ''
    if (wanted === this.current) return
    this.current = wanted
    // One after the other: opening a microphone takes a moment.
    this.work = this.work.then(() => this.apply(wanted)).catch(() => undefined)
  }

  /** Another microphone was plugged in, or the one in use is gone. */
  restart() {
    if (!this.current) return
    this.current = ''
    this.update()
  }

  private async apply(wanted: string) {
    if (wanted !== this.current) return
    await this.microphone.stop()
    if (!wanted) {
      earStore.set({ open: false })
      return
    }
    const { desktop } = settingsStore.get()
    if (!desktop) return
    const { snap, snapSensitivity } = desktop
    let detector: SnapDetector | null = null
    let listener: Listener | null = null
    try {
      await this.microphone.start(
        (samples, rate) => {
          if (snap !== 'off') {
            detector ??= new SnapDetector(rate, snap, snapSensitivity, this.onSnap, () =>
              earStore.set((state) => ({ cracks: state.cracks + 1 })),
            )
            detector.push(samples)
          }
          if (wanted.endsWith('true')) {
            listener ??= new Listener(rate, this.onSaid)
            listener.push(samples)
          }
        },
        { natural: true },
      )
      earStore.set({ open: true, failed: false })
    } catch {
      earStore.set({ open: false, failed: true })
    }
  }

  private onSnap = () => {
    earStore.set((state) => ({ snaps: state.snaps + 1 }))
    if (!earStore.get().testing) window.hooloDesktop?.callPet('snap')
  }

  private onSaid = (samples: Float32Array) => {
    const { teaching, taught, testing } = earStore.get()
    const heard = describe(samples)
    if (teaching) {
      if (!fits(heard, teaching)) {
        // Two that differ: nobody knows which one was meant, so the newer one counts.
        earStore.set({ odd: true, teaching: teaching.length === 1 ? [heard] : teaching })
        return
      }
      const examples = [...teaching, heard]
      if (examples.length < CALLS_TO_TEACH) {
        earStore.set({ teaching: examples, odd: false })
        return
      }
      saveCall(examples)
      earStore.set({ taught: examples, teaching: null, odd: false, calls: 0 })
      return
    }
    const { desktop } = settingsStore.get()
    if (!desktop?.callEnabled || !isCall(heard, taught, desktop.callSensitivity)) return
    earStore.set((state) => ({ calls: state.calls + 1 }))
    if (!testing) window.hooloDesktop?.callPet('snap')
  }

  close() {
    this.current = ''
    void this.microphone.stop()
    earStore.set({ open: false })
  }
}

const publish = () => {
  const { state, muted, error, looking } = liveStore.get()
  window.hooloDesktop?.publishLive({
    state,
    muted,
    error,
    looking,
    ear: earStore.get().open,
    recording: recordingStore.get().phase === 'recording',
    controlling: controlStore.get().control !== null,
  })
}

const act = (action: string, text: string) => {
  const running = isLive(liveStore.get().state)
  if (action === 'talk' && !running) void live.start({ endWhenQuiet: true })
  if (action === 'stop') void live.stop()
  if (action === 'mute') void live.toggleMute()
  if (action === 'share') live.look(!liveStore.get().looking)
  if (action === 'say') live.sendText(text)
}

/** For the main window: listens for snaps and does what the corner asks for. */
export const connectCompanion = () => {
  const desktop = window.hooloDesktop
  if (!desktop) return () => undefined
  const ear = new Ear()
  const listen = () => ear.update()
  let allowed: boolean | null = null
  const allow = () => {
    const ready = settingsStore.get().general?.onboarding_completed === true
    if (ready === allowed) return
    allowed = ready
    desktop.allowPet(ready)
  }
  const lookForFullScreen = async () => {
    const settings = settingsStore.get().desktop
    if (
      !settings?.petEnabled ||
      !settings.petHideFullScreen ||
      client.status.get().value !== 'online'
    )
      return
    const { full } = await client.request<{ full: boolean }>('screen.full')
    desktop.setFullScreen(full)
  }
  const askWord = () => {
    if (
      !settingsStore.get().desktop?.petWords ||
      focusStore.get().focus.phase === 'focus' ||
      isLive(liveStore.get().state)
    )
      return
    if (mayAsk() && dueWords(wordStore.get().words).length > 0) desktop.callPet('word')
  }
  const wordTimer = setInterval(askWord, WORDS_EVERY_MS)
  const timer = setInterval(
    () => void lookForFullScreen().catch(() => undefined),
    FULL_SCREEN_EVERY_MS,
  )
  const stops = [
    settingsStore.subscribe(listen),
    settingsStore.subscribe(allow),
    chatStore.subscribe(listen),
    client.status.subscribe(listen),
    liveStore.subscribe(listen),
    liveStore.subscribe(publish),
    earStore.subscribe(publish),
    earStore.subscribe(listen),
    recordingStore.subscribe(listen),
    recordingStore.subscribe(publish),
    controlStore.subscribe(publish),
    desktop.onLiveAction(act),
    desktop.onLocked((locked) => {
      ear.lock(locked)
      if (locked) live.look(false)
    }),
  ]
  const onDevices = () => ear.restart()
  navigator.mediaDevices?.addEventListener('devicechange', onDevices)
  allow()
  listen()
  publish()
  return () => {
    clearInterval(timer)
    clearInterval(wordTimer)
    navigator.mediaDevices?.removeEventListener('devicechange', onDevices)
    stops.forEach((stop) => stop())
    ear.close()
  }
}
