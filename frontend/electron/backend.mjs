import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { closeSync, openSync } from 'node:fs'
import { setTimeout as delay } from 'node:timers/promises'

import { canRestartBackend, findPort } from './runtime.mjs'

const START_TIMEOUT_MS = 60_000
const STOP_TIMEOUT_MS = 12_000

/** Starts, watches and stops the Python service that does Hoolo's work. */
export class Backend {
  #options
  #process = null
  #address = null
  #ready = Promise.resolve()
  #stopping = false
  #restarts = []
  #token = randomBytes(32).toString('hex')
  #instance = randomBytes(16).toString('hex')

  /** options: launch {command, args, cwd}, port, env, logs, onGiveUp */
  constructor(options) {
    this.#options = options
  }

  get pid() {
    return this.#process?.pid ?? null
  }

  /** Resolves as soon as the service answers, also while it is being restarted. */
  async connection() {
    await this.#ready
    return { url: `${this.#address.replace('http', 'ws')}/ws`, token: this.#token }
  }

  start() {
    this.#ready = this.#launch()
    // Whoever needs the connection sees the failure; here it must not count as unhandled.
    this.#ready.catch(() => undefined)
    return this.#ready
  }

  async stop() {
    this.#stopping = true
    const child = this.#process
    if (!child || child.exitCode !== null) return
    const exited = new Promise((resolve) => child.once('exit', resolve))
    const asked = await this.#ask('/shutdown', { method: 'POST' }).then(
      (response) => response.status === 202,
      () => false,
    )
    if (asked) await Promise.race([exited, delay(STOP_TIMEOUT_MS)])
    if (child.exitCode === null) {
      this.#options.logs.write('backend did not stop in time and was ended')
      child.kill()
      await Promise.race([exited, delay(2_000)])
    }
    this.#options.logs.write('backend stopped')
  }

  #ask(path, options = {}) {
    return fetch(`${this.#address}${path}`, {
      ...options,
      headers: { Authorization: `Bearer ${this.#token}` },
      signal: AbortSignal.timeout(3_000),
    })
  }

  async #launch() {
    const { launch, logs, env, port: preferred } = this.#options
    const port = await findPort(preferred)
    if (port !== preferred) logs.write(`port ${preferred} is in use, using ${port}`)
    this.#address = `http://127.0.0.1:${port}`

    const output = openSync(logs.backend, 'a')
    const child = spawn(launch.command, launch.args, {
      cwd: launch.cwd,
      windowsHide: true,
      stdio: ['ignore', output, output],
      env: {
        ...process.env,
        ...env,
        PYTHONUTF8: '1',
        HOOLO_PORT: String(port),
        HOOLO_PARENT_PID: String(process.pid),
        HOOLO_WEBSOCKET_TOKEN: this.#token,
        HOOLO_INSTANCE_ID: this.#instance,
      },
    })
    closeSync(output)
    this.#process = child
    let failure = null
    child.once('error', (error) => {
      failure = error
    })
    child.once('exit', (code, signal) => {
      logs.write(`backend exited code=${code} signal=${signal}`)
      if (this.#process === child) this.#process = null
    })

    const deadline = Date.now() + START_TIMEOUT_MS
    while (Date.now() < deadline) {
      if (failure) throw failure
      if (child.exitCode !== null)
        throw new Error(`Backend closed while starting (code ${child.exitCode}).`)
      if (await this.#isOurs()) {
        logs.write(`backend ready pid=${child.pid} port=${port}`)
        child.once('exit', () => void this.#recover())
        return
      }
      await delay(150)
    }
    child.kill()
    throw new Error('Backend did not become ready.')
  }

  /** Another program may answer on the port, so the answer must name this start. */
  async #isOurs() {
    try {
      const response = await this.#ask('/health')
      return response.ok && (await response.json()).instance_id === this.#instance
    } catch {
      return false
    }
  }

  async #recover() {
    if (this.#stopping) return
    const { logs, onGiveUp } = this.#options
    const { allowed, attempts } = canRestartBackend({ attempts: this.#restarts })
    this.#restarts = [...attempts, Date.now()]
    if (!allowed) {
      logs.write('backend restart limit reached')
      onGiveUp()
      return
    }
    logs.write(`backend restart ${this.#restarts.length}`)
    try {
      await this.start()
    } catch (error) {
      logs.write(error)
      await this.#recover()
    }
  }
}
