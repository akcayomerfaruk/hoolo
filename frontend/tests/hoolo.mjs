import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const packaged = process.env.HOOLO_TEST_EXECUTABLE

export const isRunning = (pid) => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

/** Starts the real app with its own folder, port and vault entries. */
export const startHoolo = (environment = {}, options = []) => {
  const folder = mkdtempSync(path.join(tmpdir(), 'hoolo-start-'))
  const marker = path.join(folder, 'marker.json')
  const env = Object.fromEntries(
    Object.entries(process.env).filter(
      ([name]) => !name.startsWith('HOOLO_') && name !== 'ELECTRON_RUN_AS_NODE',
    ),
  )
  Object.assign(env, {
    HOOLO_RENDERER_MODE: 'production',
    HOOLO_PRODUCTION_SMOKE: '1',
    HOOLO_SMOKE_MARKER: marker,
    HOOLO_USER_DATA_DIR: folder,
    HOOLO_CREDENTIAL_PREFIX: 'Hoolo-Test/',
    HOOLO_PORT: '8641',
    HOOLO_SMOKE_SCREENSHOT: process.env.HOOLO_TEST_SCREENSHOT ?? '',
    ...environment,
  })
  const command = packaged ?? createRequire(import.meta.url)('electron')
  const run = (extra) =>
    spawn(command, [...(packaged ? [] : [frontend]), ...extra], { env, stdio: 'ignore' })
  const child = run(options)
  const exited = new Promise((resolve) => child.once('exit', resolve))
  const reached = async () => {
    for (let waited = 0; waited < 40_000 && !existsSync(marker); waited += 200) await delay(200)
    await delay(200)
    return JSON.parse(readFileSync(marker, 'utf8'))
  }
  return { child, exited, reached, folder, marker, run }
}

export const waitUntilGone = async (pid) => {
  for (let waited = 0; waited < 20_000 && isRunning(pid); waited += 200) await delay(200)
  return !isRunning(pid)
}

export const remove = async (folder) => {
  await delay(500)
  rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 })
}

/** Talks to a page of the running app the way the developer tools do. */
export const openPage = async (port, wanted) => {
  let target
  for (let waited = 0; waited < 20_000 && !target; waited += 200) {
    const targets = await fetch(`http://127.0.0.1:${port}/json`).then(
      (response) => response.json(),
      () => [],
    )
    target = targets.find((item) => item.type === 'page' && wanted(item.url))
    if (!target) await delay(200)
  }
  if (!target) throw new Error('The page did not open.')
  const socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    socket.onopen = resolve
    socket.onerror = reject
  })
  const waiting = new Map()
  let id = 0
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data)
    waiting.get(message.id)?.resolve(message.result)
    waiting.delete(message.id)
  }
  socket.onclose = () => waiting.forEach(({ reject }) => reject(new Error('The page closed.')))
  const call = (method, params) =>
    new Promise((resolve, reject) => {
      if (socket.readyState !== WebSocket.OPEN) {
        reject(new Error('The page closed.'))
        return
      }
      waiting.set(++id, { resolve, reject })
      setTimeout(
        () => reject(new Error(`No answer: ${JSON.stringify(params).slice(0, 200)}`)),
        8_000,
      ).unref()
      socket.send(JSON.stringify({ id, method, params }))
    })
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await call('Runtime.evaluate', {
      expression: `(async () => (${expression}))()`,
      awaitPromise: true,
      returnByValue: true,
    })
    if (exceptionDetails)
      throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text)
    return result.value
  }
  /** Repeats a question to the page until the answer is yes. */
  const until = async (expression) => {
    for (let waited = 0; waited < 15_000; waited += 150) {
      if (await evaluate(expression)) return true
      await delay(150)
    }
    throw new Error(`Never became true: ${expression}`)
  }
  return { call, evaluate, until, close: () => socket.close() }
}
