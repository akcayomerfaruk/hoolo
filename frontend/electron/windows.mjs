import { app, BrowserWindow, screen } from 'electron'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
export const ICON = path.join(here, '../assets/hoolo.ico')

const DEFAULT_SIZE = { width: 1180, height: 780 }
const QUICK_SIZE = { width: 680, height: 430 }

/** The country is the region chosen in Windows; its weather is not asked for before the user picks a city. */
const webPreferences = () => ({
  additionalArguments: [
    `--hoolo-version=${app.getVersion()}`,
    `--hoolo-country=${app.getLocaleCountryCode()}`,
  ],
  preload: path.join(here, 'preload.cjs'),
  nodeIntegration: false,
  contextIsolation: true,
  sandbox: true,
  webSecurity: true,
  // Dictionaries would be downloaded from the internet.
  spellcheck: false,
  // Alarms and conversations go on while the window is hidden.
  backgroundThrottling: false,
})

const load = (window, { production, hash = '' }) => {
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  if (production) return window.loadFile(path.join(here, '../dist/index.html'), { hash })
  return window.loadURL(`http://127.0.0.1:5173/#${hash}`)
}

/** The page stops every movement while nobody can see it. */
const tellWhenSeen = (window) => {
  const tell = () =>
    !window.isDestroyed() &&
    window.webContents.send('hoolo:seen', window.isVisible() && !window.isMinimized())
  for (const change of ['show', 'hide', 'minimize', 'restore']) window.on(change, tell)
  window.webContents.on('did-finish-load', tell)
}

/** The place the window had, unless that screen is gone. */
const visibleBounds = (saved) => {
  if (!saved) return DEFAULT_SIZE
  const { workArea } = screen.getDisplayMatching(saved)
  const overlapsX =
    Math.min(saved.x + saved.width, workArea.x + workArea.width) - Math.max(saved.x, workArea.x)
  const isTitleVisible = saved.y >= workArea.y - 10 && saved.y < workArea.y + workArea.height - 60
  return overlapsX > 120 && isTitleVisible
    ? { x: saved.x, y: saved.y, width: saved.width, height: saved.height }
    : DEFAULT_SIZE
}

const zoomWithKeys = (window) =>
  window.webContents.on('before-input-event', (event, input) => {
    if (input.type !== 'keyDown' || !input.control || input.alt || input.shift) return
    const contents = window.webContents
    const level = {
      '+': contents.getZoomLevel() + 0.5,
      '=': contents.getZoomLevel() + 0.5,
      '-': contents.getZoomLevel() - 0.5,
      0: 0,
    }[input.key]
    if (level === undefined) return
    event.preventDefault()
    contents.setZoomLevel(Math.max(-2, Math.min(4, level)))
  })

export const createMainWindow = ({ production, saved, onBounds }) => {
  const window = new BrowserWindow({
    ...visibleBounds(saved),
    minWidth: 760,
    minHeight: 560,
    icon: ICON,
    title: 'Hoolo',
    frame: false,
    show: false,
    backgroundColor: '#0a0f18',
    webPreferences: webPreferences(),
  })
  if (saved?.maximized) window.maximize()
  const remember = () =>
    !window.isDestroyed() &&
    onBounds({ ...window.getNormalBounds(), maximized: window.isMaximized() })
  window.on('hide', remember)
  window.on('close', remember)
  zoomWithKeys(window)
  tellWhenSeen(window)
  void load(window, { production })
  return window
}

export const createQuickWindow = ({ production }) => {
  const window = new BrowserWindow({
    ...QUICK_SIZE,
    icon: ICON,
    title: 'Hoolo',
    frame: false,
    show: false,
    resizable: false,
    maximizable: false,
    minimizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    backgroundColor: '#0a0f18',
    webPreferences: webPreferences(),
  })
  tellWhenSeen(window)
  void load(window, { production, hash: 'quick' })
  return window
}

/** The companion in the corner. It takes the keyboard only while its panel is open for writing. */
export const createPetWindow = ({ production, bounds }) => {
  const window = new BrowserWindow({
    ...bounds,
    icon: ICON,
    title: 'Hoolo',
    frame: false,
    show: false,
    transparent: true,
    backgroundColor: '#00000000',
    hasShadow: false,
    thickFrame: false,
    resizable: false,
    maximizable: false,
    minimizable: false,
    fullscreenable: false,
    focusable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    webPreferences: webPreferences(),
  })
  tellWhenSeen(window)
  void load(window, { production, hash: 'pet' })
  return window
}

/** In the upper part of the screen the user is working on. */
export const placeQuickWindow = (window) => {
  const { workArea } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
  window.setBounds({
    ...QUICK_SIZE,
    x: Math.round(workArea.x + (workArea.width - QUICK_SIZE.width) / 2),
    y: Math.round(workArea.y + workArea.height * 0.18),
  })
}
