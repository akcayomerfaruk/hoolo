const { contextBridge, ipcRenderer, webUtils } = require('electron')

const ask = (channel, ...values) => ipcRenderer.invoke(`hoolo:${channel}`, ...values)
const tell = (channel, ...values) => ipcRenderer.send(`hoolo:${channel}`, ...values)
const listen = (channel, listener) => {
  const forward = (_event, ...values) => listener(...values)
  ipcRenderer.on(`hoolo:${channel}`, forward)
  return () => ipcRenderer.removeListener(`hoolo:${channel}`, forward)
}

// The page sees these functions and nothing else of Electron or Node.
const given = (name) =>
  process.argv
    .find((argument) => argument.startsWith(`--hoolo-${name}=`))
    ?.slice(`--hoolo-${name}=`.length) ?? ''

contextBridge.exposeInMainWorld('hooloDesktop', {
  version: given('version'),
  country: given('country'),
  windowControl: (action) => tell('window', action),
  getConnection: () => ask('connection'),
  openExternalUrl: (url) => ask('open-url', url),
  getPreferences: () => ask('preferences'),
  setPreferences: (changes) => ask('preferences-change', changes),
  setLanguage: (language) => tell('language', language),
  chooseFile: (kind) => ask('choose-file', kind),
  chooseFolder: () => ask('choose-folder'),
  chooseBackupTarget: () => ask('backup-target'),
  saveText: (filename, content) => ask('save-text', filename, content),
  pathForFile: (file) => webUtils.getPathForFile(file),
  openFolder: (kind) => ask('open-folder', kind),
  exportTechnicalLogs: () => ask('export-logs'),
  restart: (options) => ask('restart', options),
  notify: (title, body) => tell('notify', title, body),
  showMain: (route) => tell('show-main', route),
  hideQuick: () => tell('hide-quick'),
  // The companion in the corner; the main window holds the microphone and the live conversation.
  publishLive: (state) => tell('live-state', state),
  getLive: () => ask('live-state'),
  onLive: (listener) => listen('live-state', listener),
  askLive: (action, text) => tell('live-action', action, text),
  onLiveAction: (listener) => listen('live-action', listener),
  callPet: (by) => tell('pet-call', by),
  onLocked: (listener) => listen('locked', listener),
  onPetCalled: (listener) => listen('pet-called', listener),
  openPet: (options) => tell('pet-open', options),
  onPetLayout: (listener) => listen('pet-layout', listener),
  movePet: (phase) => tell('pet-move', phase),
  showPetMenu: () => tell('pet-menu'),
  setFullScreen: (full) => tell('pet-full-screen', full),
  allowPet: (allowed) => tell('pet-allow', allowed),
  choosePetPicture: () => ask('pet-picture'),
  onPreferences: (listener) => listen('preferences', listener),
  onNavigate: (listener) => listen('navigate', listener),
  onQuickShown: (listener) => listen('quick-shown', listener),
  onSeen: (listener) => listen('seen', listener),
})
