/** Decisions of the desktop shell that need no Electron, so they can be tested on their own. */
import { existsSync } from 'node:fs'
import { createServer } from 'node:net'
import path from 'node:path'

export const DEFAULT_PORT = 8555
const MAX_URL_LENGTH = 2048

export const usesProductionRenderer = ({ packaged, mode }) => packaged || mode === 'production'

export function resolveBackendLaunch({ packaged, resourcesPath, projectRoot }) {
  if (packaged) {
    const executable = path.join(resourcesPath, 'backend', 'hoolo-backend.exe')
    if (!existsSync(executable)) throw new Error(`Missing backend: ${executable}`)
    return { command: executable, args: [], cwd: path.dirname(executable) }
  }
  const python = path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
  const entrypoint = path.join(projectRoot, 'backend', 'main.py')
  for (const file of [python, entrypoint]) {
    if (!existsSync(file)) throw new Error(`Missing development file: ${file}`)
  }
  return { command: python, args: [entrypoint], cwd: projectRoot }
}

export const dataPaths = (userData) => ({
  dataDirectory: path.join(userData, 'data'),
  logDirectory: path.join(userData, 'logs'),
})

/** A backend that keeps crashing is not started forever. */
export function canRestartBackend({
  attempts,
  now = Date.now(),
  windowMs = 60_000,
  maxAttempts = 2,
}) {
  const recentAttempts = attempts.filter((timestamp) => now - timestamp < windowMs)
  return { allowed: recentAttempts.length < maxAttempts, attempts: recentAttempts }
}

export const requestedPort = (value) => {
  const port = Number(value)
  return Number.isInteger(port) && port >= 1024 && port <= 65_535 ? port : DEFAULT_PORT
}

const tryPort = (port) =>
  new Promise((resolve, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen({ port, host: '127.0.0.1', exclusive: true }, () => {
      const { port: free } = server.address()
      server.close(() => resolve(free))
    })
  })

/** The usual port, or any free one when another program already has it. */
export const findPort = (preferred) => tryPort(preferred).catch(() => tryPort(0))

/** Only ordinary web pages leave Hoolo. */
export const webAddress = (target) => {
  if (typeof target !== 'string' || target.length > MAX_URL_LENGTH) return null
  try {
    const url = new URL(target)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : null
  } catch {
    return null
  }
}

const ACCELERATOR_KEYS = {
  ArrowUp: 'Up',
  ArrowDown: 'Down',
  ArrowLeft: 'Left',
  ArrowRight: 'Right',
  '+': 'Plus',
}

/** "Ctrl+ArrowUp" as pressed in the settings becomes "Ctrl+Up" for Windows. */
export const accelerator = (shortcut) => {
  const match = /^((?:(?:Ctrl|Alt|Shift)\+)*)(.+)$/.exec(shortcut)
  return match ? `${match[1]}${ACCELERATOR_KEYS[match[2]] ?? match[2]}` : shortcut
}

const PET_FIGURE = { small: 64, medium: 84, large: 112 }
const PET_MARGIN = 10
const PET_PANEL = { width: 360, height: 430 }
/** One question needs less room. */
const PET_PANEL_SMALL = 300

/**
 * Where the companion's window goes. `place` is the middle of the figure and stays where it is;
 * the panel opens towards the middle of the screen.
 */
export const petLayout = ({ place, size, open, small = false, workArea }) => {
  const box = PET_FIGURE[size] + 2 * PET_MARGIN
  const inside = (value, start, length) =>
    Math.round(Math.max(start + box / 2, Math.min(start + length - box / 2, value)))
  const middle = {
    x: inside(place?.x ?? Infinity, workArea.x, workArea.width),
    y: inside(place?.y ?? Infinity, workArea.y, workArea.height),
  }
  const left = middle.x > workArea.x + workArea.width / 2
  const above = middle.y > workArea.y + workArea.height / 2
  /** From the outer edge of the figure towards the middle, as far as the screen goes. */
  const reach = (wanted, backwards, centre, from, room) => {
    const free = backwards ? centre + box / 2 - from : from + room - centre + box / 2
    const length = open ? Math.min(wanted, free) : box
    return [backwards ? centre + box / 2 - length : centre - box / 2, length]
  }
  const [x, width] = reach(PET_PANEL.width, left, middle.x, workArea.x, workArea.width)
  const [y, height] = reach(
    (small ? PET_PANEL_SMALL : PET_PANEL.height) + box,
    above,
    middle.y,
    workArea.y,
    workArea.height,
  )
  return { middle, left, above, bounds: { x, y, width, height } }
}

/** A name Windows accepts, without any folder in it. */
export const safeFilename = (name) => {
  const clean = [...String(name)]
    .map((character) => (character < ' ' || '<>:"/\\|?*'.includes(character) ? ' ' : character))
    .join('')
    .replace(/\s+/g, ' ')
    .replace(/^[. ]+|[. ]+$/g, '')
    .slice(0, 120)
  return clean || 'Hoolo.txt'
}
