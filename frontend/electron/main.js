import {
  app,
  BrowserWindow,
  dialog,
  globalShortcut,
  ipcMain,
  Menu,
  Notification,
  powerMonitor,
  powerSaveBlocker,
  screen,
  session,
  shell,
  Tray,
} from 'electron'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { Backend } from './backend.mjs'
import { Logs } from './logs.mjs'
import { Pet } from './pet.mjs'
import { Preferences } from './preferences.mjs'
import {
  accelerator,
  dataPaths,
  requestedPort,
  resolveBackendLaunch,
  safeFilename,
  usesProductionRenderer,
  webAddress,
} from './runtime.mjs'
import { textsFor } from './texts.mjs'
import { createMainWindow, createQuickWindow, ICON, placeQuickWindow } from './windows.mjs'

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const production = usesProductionRenderer({
  packaged: app.isPackaged,
  mode: process.env.HOOLO_RENDERER_MODE,
})
const smokeTest = process.env.HOOLO_PRODUCTION_SMOKE === '1'
const startsHidden = process.argv.includes('--hidden')
/** The portable version unpacks itself elsewhere; this is the file the user started. */
const executable = process.env.PORTABLE_EXECUTABLE_FILE || process.execPath

// A test, or running from the source code, never touches the data of the installed app.
const separateData =
  process.env.HOOLO_USER_DATA_DIR || (app.isPackaged ? '' : path.join(projectRoot, '.hoolo-dev'))
if (separateData) {
  mkdirSync(path.resolve(separateData), { recursive: true })
  app.setPath('userData', path.resolve(separateData))
}

let logs
let preferences
let backend
let mainWindow = null
let quickWindow = null
let tray = null
let pet = null
let quickShortcutActive = false
let petShortcutActive = false
let textShortcutActive = false
/** What the main window last said about its live conversation. */
let liveState = null
let quitting = false
let backendStopped = false

const text = () => textsFor(preferences.values.language)

// ── Windows ───────────────────────────────────────────────────────────────

const showMain = (route) => {
  if (!mainWindow || mainWindow.isDestroyed()) return
  if (mainWindow.isMinimized()) mainWindow.restore()
  mainWindow.show()
  mainWindow.focus()
  if (typeof route === 'string' && /^[a-z]+(\/[a-z]+)?$/.test(route))
    mainWindow.webContents.send('hoolo:navigate', route)
}

const ownWindows = () =>
  [mainWindow, quickWindow, pet?.window].filter((window) => window && !window.isDestroyed())

const hideQuick = () => {
  if (quickWindow && !quickWindow.isDestroyed()) quickWindow.hide()
}

const showQuick = () => {
  if (quickWindow?.isVisible()) {
    hideQuick()
    return
  }
  if (!quickWindow || quickWindow.isDestroyed()) {
    quickWindow = createQuickWindow({ production })
    quickWindow.on('blur', hideQuick)
  }
  placeQuickWindow(quickWindow)
  quickWindow.show()
  quickWindow.focus()
  quickWindow.webContents.send('hoolo:quick-shown')
}

const openMainWindow = () => {
  mainWindow = createMainWindow({
    production,
    saved: preferences.values.window,
    onBounds: (bounds) => preferences.update({ window: bounds }),
  })
  mainWindow.once('ready-to-show', () => {
    if (smokeTest) return
    if (!startsHidden) mainWindow.show()
    else if (!preferences.values.background) mainWindow.minimize()
  })
  mainWindow.on('close', (event) => {
    if (!quitting && liveState?.recording) {
      // Closing the window by habit would end the recording.
      event.preventDefault()
      mainWindow.minimize()
      notify(text().recordingTitle, text().recordingBody)
      return
    }
    if (quitting || !preferences.values.background) return
    event.preventDefault()
    mainWindow.hide()
    if (!preferences.values.backgroundExplained) {
      preferences.update({ backgroundExplained: true })
      notify(text().backgroundTitle, text().backgroundBody)
    }
  })
  mainWindow.on('closed', () => {
    pet?.close()
    app.quit()
  })
  for (const change of ['focus', 'blur', 'show', 'hide', 'minimize', 'restore'])
    mainWindow.on(change, () => pet?.update())
  mainWindow.webContents.on('render-process-gone', (_event, details) => {
    logs.write(`page process gone: ${details.reason}`)
    liveState = null
    stayAwake(false)
    pet?.setNeeded(false)
    if (!quitting && details.reason !== 'clean-exit') mainWindow.webContents.reload()
  })
}

/** A meeting is not lost because the computer falls asleep in it. The screen may still turn off. */
let awake = null
const stayAwake = (wanted) => {
  if (wanted === (awake !== null)) return
  if (wanted) awake = powerSaveBlocker.start('prevent-app-suspension')
  else {
    powerSaveBlocker.stop(awake)
    awake = null
  }
}

const notify = (title, body, onClick = showMain) => {
  if (!Notification.isSupported()) return
  const notification = new Notification({
    title: String(title).slice(0, 100),
    body: String(body).slice(0, 300),
    icon: ICON,
  })
  notification.on('click', () => onClick())
  notification.show()
}

// ── Preferences ───────────────────────────────────────────────────────────

const updateTray = () => {
  if (!preferences.values.background) {
    tray?.destroy()
    tray = null
    return
  }
  if (!tray) {
    tray = new Tray(ICON)
    tray.setToolTip('Hoolo')
    tray.on('click', () => showMain())
  }
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: text().open, click: () => showMain() },
      { label: text().quick, click: showQuick, visible: preferences.values.quickEnabled },
      { type: 'separator' },
      { label: text().quit, click: () => app.quit() },
    ]),
  )
}

const updateShortcut = () => {
  globalShortcut.unregisterAll()
  const { quickEnabled, quickShortcut, petEnabled, petShortcut, textEnabled, textShortcut } =
    preferences.values
  const register = (wanted, shortcut, action) => {
    if (smokeTest || !wanted) return false
    try {
      return globalShortcut.register(accelerator(shortcut), action)
    } catch (error) {
      logs.write(error)
      return false
    }
  }
  quickShortcutActive = register(quickEnabled, quickShortcut, showQuick)
  petShortcutActive = register(petEnabled, petShortcut, () => pet.call('shortcut'))
  textShortcutActive = register(petEnabled && textEnabled, textShortcut, () => pet.call('text'))
}

/** Right-clicking Hoolo on the taskbar also offers the quick window. */
const updateTaskbarMenu = () => {
  const visible = app.isPackaged && preferences.values.quickEnabled
  app.setUserTasks(
    visible
      ? [
          {
            program: executable,
            arguments: '--quick',
            iconPath: executable,
            iconIndex: 0,
            title: text().quick,
            description: '',
          },
        ]
      : [],
  )
}

const updateLoginItem = () => {
  if (!app.isPackaged || separateData) return
  app.setLoginItemSettings({
    openAtLogin: preferences.values.launchAtLogin,
    path: executable,
    args: ['--hidden'],
    name: 'Hoolo',
  })
}

/** What the settings page shows and may change. */
const PUBLIC_PREFERENCES = [
  'background',
  'launchAtLogin',
  'quickEnabled',
  'quickShortcut',
  'petEnabled',
  'petKind',
  'petSize',
  'petHideFullScreen',
  'petShortcut',
  'petWords',
  'textEnabled',
  'textShortcut',
  'snap',
  'snapSensitivity',
  'callEnabled',
  'callSensitivity',
]

const publicPreferences = () => {
  const chosen = Object.fromEntries(
    PUBLIC_PREFERENCES.map((name) => [name, preferences.values[name]]),
  )
  return {
    ...chosen,
    quickShortcutActive,
    petShortcutActive,
    textShortcutActive,
    petPicture: chosen.petKind === 'custom' ? pet.picture : null,
  }
}

const changePreferences = (changes) => {
  const asked = changes && typeof changes === 'object' ? changes : {}
  preferences.update(
    Object.fromEntries(
      PUBLIC_PREFERENCES.filter((name) => Object.hasOwn(asked, name)).map((name) => [
        name,
        asked[name],
      ]),
    ),
  )
  updateTray()
  updateShortcut()
  updateTaskbarMenu()
  updateLoginItem()
  pet.update()
  const current = publicPreferences()
  for (const window of ownWindows()) window.webContents.send('hoolo:preferences', current)
  return current
}

const choosePetPicture = async () => {
  const filters = [{ name: text().pictures, extensions: ['png', 'jpg', 'jpeg', 'webp', 'bmp'] }]
  const { filePaths } = await dialog.showOpenDialog(mainWindow, {
    properties: ['openFile'],
    filters,
  })
  if (!filePaths[0]) return null
  if (!pet.savePicture(filePaths[0])) return false
  changePreferences({ petKind: 'custom' })
  return true
}

// ── What the page may ask for ─────────────────────────────────────────────

/** Extensions the document reader understands; the backend checks again. */
const DOCUMENTS = [
  'pdf',
  'docx',
  'pptx',
  'xlsx',
  'html',
  'htm',
  'txt',
  'md',
  'csv',
  'json',
  'log',
  'png',
  'jpg',
  'jpeg',
  'bmp',
  'webp',
]

const chooseFile = async (kind) => {
  const filters = {
    document: [
      { name: text().documents, extensions: DOCUMENTS },
      { name: '*', extensions: ['*'] },
    ],
    backup: [{ name: text().backups, extensions: ['zip'] }],
    google: [{ name: text().googleFile, extensions: ['json'] }],
  }[kind]
  if (!filters) return null
  const result = await dialog.showOpenDialog(mainWindow, { properties: ['openFile'], filters })
  return result.canceled ? null : (result.filePaths[0] ?? null)
}

const chooseTarget = async (filename, extension, name) => {
  const result = await dialog.showSaveDialog(mainWindow, {
    defaultPath: path.join(app.getPath('documents'), safeFilename(filename)),
    filters: [{ name, extensions: [extension] }],
  })
  return result.canceled ? null : result.filePath || null
}

const today = () => new Date().toLocaleDateString('sv-SE')

const saveText = async (filename, content) => {
  const extension = path.extname(String(filename)).slice(1) || 'txt'
  const target = await chooseTarget(filename, extension, text().textFile)
  if (target) writeFileSync(target, String(content), 'utf8')
  return Boolean(target)
}

const exportLogs = async () => {
  const target = await chooseTarget(`${text().logName} ${today()}.txt`, 'txt', text().textFile)
  if (!target) return { exported: false }
  writeFileSync(target, logs.report({ version: app.getVersion(), empty: text().noLog }), 'utf8')
  return { exported: true, path: target }
}

const restart = (options) => {
  if (options?.forget === true) {
    preferences.forget()
    pet.forgetPicture()
    updateLoginItem()
  }
  app.relaunch({
    execPath: executable,
    args: process.argv.slice(1).filter((argument) => argument !== '--hidden'),
  })
  app.quit()
}

const windowControls = {
  minimize: (window) => window.minimize(),
  maximize: (window) => (window.isMaximized() ? window.unmaximize() : window.maximize()),
  close: (window) => window.close(),
}

/** Only Hoolo's own page may call; anything embedded in it may not. */
const isOwnPage = (event) =>
  ownWindows().some((window) => event.sender === window.webContents) &&
  event.senderFrame === event.sender.mainFrame

const isMainPage = (event) => event.sender === mainWindow?.webContents
const isPetPage = (event) => event.sender === pet?.window?.webContents

/** The companion asks, the main window with the microphone acts. */
const LIVE_ACTIONS = ['talk', 'stop', 'mute', 'share', 'say']
const actLive = (action, words) => {
  if (LIVE_ACTIONS.includes(action) && !mainWindow.isDestroyed())
    mainWindow.webContents.send('hoolo:live-action', action, String(words ?? '').slice(0, 8_000))
}

const connectPage = () => {
  const answers = {
    connection: () => backend.connection(),
    'open-url': async (target) => {
      const url = webAddress(target)
      if (url) await shell.openExternal(url)
      return Boolean(url)
    },
    preferences: publicPreferences,
    'preferences-change': changePreferences,
    'choose-file': chooseFile,
    'choose-folder': async () =>
      (await dialog.showOpenDialog(mainWindow, { properties: ['openDirectory'] })).filePaths[0] ??
      null,
    'backup-target': () =>
      chooseTarget(`${text().backupName} ${today()}.zip`, 'zip', text().backups),
    'save-text': saveText,
    'open-folder': async (kind) => {
      const { dataDirectory, logDirectory } = dataPaths(app.getPath('userData'))
      await shell.openPath(kind === 'logs' ? logDirectory : dataDirectory)
    },
    'export-logs': exportLogs,
    restart,
    'live-state': () => liveState,
    'pet-picture': choosePetPicture,
  }
  for (const [name, answer] of Object.entries(answers)) {
    ipcMain.handle(`hoolo:${name}`, (event, ...values) => {
      if (!isOwnPage(event)) throw new Error('Refused.')
      return answer(...values)
    })
  }

  const orders = {
    window: (event, action) => {
      const window = BrowserWindow.fromWebContents(event.sender)
      if (window && Object.hasOwn(windowControls, action)) windowControls[action](window)
    },
    language: (_event, language) => {
      if (language === preferences.values.language) return
      preferences.update({ language })
      updateTray()
      updateTaskbarMenu()
    },
    'live-state': (event, state) => {
      if (!isMainPage(event)) return
      liveState = state
      stayAwake(state?.recording === true)
      pet.setNeeded(state?.controlling === true)
      pet.window?.webContents.send('hoolo:live-state', state)
    },
    'live-action': (event, action, words) => isPetPage(event) && actLive(action, words),
    'pet-call': (event, by) => isMainPage(event) && ['snap', 'word'].includes(by) && pet.call(by),
    'pet-allow': (event, allowed) => isMainPage(event) && pet.allow(allowed),
    'pet-open': (event, options) => isPetPage(event) && pet.open(options ?? {}),
    'pet-move': (event, phase) => isPetPage(event) && pet.move(phase),
    'pet-menu': (event) => isPetPage(event) && pet.menu(),
    'pet-full-screen': (event, full) => isMainPage(event) && pet.setFullScreen(full),
    // The main window reports events; while the user is looking at it that is enough.
    notify: (event, title, body) => {
      if (
        event.sender === mainWindow?.webContents &&
        ![mainWindow, quickWindow, pet.window].some((window) => window?.isFocused())
      )
        notify(title, body)
    },
    'show-main': (_event, route) => {
      hideQuick()
      showMain(route)
    },
    'hide-quick': hideQuick,
  }
  for (const [name, order] of Object.entries(orders)) {
    ipcMain.on(`hoolo:${name}`, (event, ...values) => isOwnPage(event) && order(event, ...values))
  }
}

/** The microphone for speaking and copying text; everything else a page could ask for is refused. */
const limitPermissions = () => {
  const allowed = (permission, details) =>
    permission === 'clipboard-sanitized-write' ||
    // Only for the sound of the computer, see below.
    permission === 'display-capture' ||
    (permission === 'media' && !(details?.mediaTypes ?? [details?.mediaType]).includes('video'))
  session.defaultSession.setPermissionRequestHandler((_contents, permission, answer, details) =>
    answer(allowed(permission, details)),
  )
  session.defaultSession.setDisplayMediaRequestHandler((request, answer) => {
    // The page gets the sound of the computer and, because a picture is required, only itself; never the screen.
    const own = mainWindow?.webContents.mainFrame
    answer(
      own && request.frame === own && request.audioRequested
        ? { video: own, audio: 'loopback' }
        : {},
    )
  })
  session.defaultSession.setPermissionCheckHandler((_contents, permission, _origin, details) =>
    allowed(permission, details),
  )
}

// ── Start and stop ────────────────────────────────────────────────────────

const createBackend = ({ dataDirectory, logDirectory }) =>
  new Backend({
    launch: resolveBackendLaunch({
      packaged: app.isPackaged,
      resourcesPath: process.resourcesPath,
      projectRoot,
    }),
    port: requestedPort(process.env.HOOLO_PORT),
    logs,
    env: {
      HOOLO_DATA_DIR: dataDirectory,
      HOOLO_LOG_DIR: logDirectory,
      // A copy run from the source code has its own keys too, so trying it out cannot delete the real ones.
      ...(app.isPackaged
        ? {}
        : { HOOLO_CREDENTIAL_PREFIX: process.env.HOOLO_CREDENTIAL_PREFIX || 'Hoolo-Dev/' }),
      HOOLO_RESOURCE_DIR: app.isPackaged ? process.resourcesPath : projectRoot,
      HOOLO_APP_EXECUTABLE: app.isPackaged ? executable : path.join(projectRoot, 'start-hoolo.bat'),
      HOOLO_RUNTIME_MODE: 'production',
    },
    onGiveUp: () => void explain(text().stoppedTitle, text().stoppedMessage, text().stoppedDetail),
  })

const explain = async (title, message, detail) => {
  const { response } = await dialog.showMessageBox({
    type: 'error',
    title,
    message,
    detail,
    buttons: [text().close, text().openLogs],
    defaultId: 0,
    cancelId: 0,
  })
  if (response === 1) await shell.openPath(logs.directory)
}

/** For the automatic test: wait until the page works, note what was reached, and close. */
const finishSmokeTest = async () => {
  const marker = process.env.HOOLO_SMOKE_MARKER
  const note = (result) => marker && writeFileSync(marker, JSON.stringify(result), 'utf8')
  try {
    await backend.connection()
    const reached = await mainWindow.webContents.executeJavaScript(`new Promise(resolve => {
      const started = Date.now();
      const look = () => {
        const page = document.querySelector('.onboarding, .navigation');
        const connected = page && !document.querySelector('.connection');
        if (connected || Date.now() - started > 20000) resolve({ connected: Boolean(connected), page: page?.className ?? null, bridge: Object.keys(window.hooloDesktop ?? {}).length });
        else setTimeout(look, 100);
      };
      look();
    })`)
    if (process.env.HOOLO_SMOKE_SCREENSHOT)
      writeFileSync(
        process.env.HOOLO_SMOKE_SCREENSHOT,
        (await mainWindow.webContents.capturePage()).toPNG(),
      )
    note({
      ...reached,
      loaded_url: mainWindow.webContents.getURL(),
      backend_pid: backend.pid,
      production,
    })
  } catch (error) {
    note({ error: String(error) })
  }
  setTimeout(() => app.quit(), Number(process.env.HOOLO_PRODUCTION_SMOKE_HOLD_MS) || 0)
}

const start = async () => {
  const paths = dataPaths(app.getPath('userData'))
  logs = new Logs(paths.logDirectory)
  logs.write(`Hoolo ${app.getVersion()} started packaged=${app.isPackaged}`)
  mkdirSync(paths.dataDirectory, { recursive: true })
  preferences = new Preferences(app.getPath('userData'), app.getLocale().slice(0, 2))
  pet = new Pet({
    preferences,
    showMain,
    text,
    production,
    directory: app.getPath('userData'),
    hidden: smokeTest,
    mainWindow: () => (mainWindow && !mainWindow.isDestroyed() ? mainWindow : null),
    act: actLive,
    change: changePreferences,
  })
  limitPermissions()
  connectPage()
  try {
    backend = createBackend(paths)
    const ready = backend.start()
    openMainWindow()
    updateTray()
    updateShortcut()
    updateTaskbarMenu()
    for (const change of ['display-added', 'display-removed', 'display-metrics-changed'])
      screen.on(change, () => pet.update())
    // Nobody may talk to Hoolo past the lock screen.
    powerMonitor.on('lock-screen', () => mainWindow?.webContents.send('hoolo:locked', true))
    powerMonitor.on('unlock-screen', () => mainWindow?.webContents.send('hoolo:locked', false))
    if (smokeTest) void finishSmokeTest()
    await ready
  } catch (error) {
    logs.write(error)
    if (!smokeTest) await explain(text().startTitle, text().startMessage, text().startDetail)
    app.quit()
  }
}

process.on('uncaughtException', (error) => logs?.write(error))
process.on('unhandledRejection', (error) =>
  logs?.write(error instanceof Error ? error : String(error)),
)

app.setAppUserModelId('com.omerfaruk.hoolo')
Menu.setApplicationMenu(null)

if (app.requestSingleInstanceLock()) {
  app.on('second-instance', (_event, argv) => {
    if (argv.includes('--quick')) showQuick()
    else if (!argv.includes('--hidden')) showMain()
  })
  app.on('window-all-closed', () => app.quit())
  app.on('web-contents-created', (_event, contents) =>
    contents.on('will-attach-webview', (event) => event.preventDefault()),
  )
  app.on('before-quit', (event) => {
    quitting = true
    pet?.close()
    if (backendStopped || !backend) return
    event.preventDefault()
    globalShortcut.unregisterAll()
    void backend.stop().finally(() => {
      backendStopped = true
      app.quit()
    })
  })
  void app.whenReady().then(start)
} else {
  app.quit()
}
