export {}

declare global {
  type DesktopPreferences = {
    /** Keep running in the notification area when the window is closed. */
    background: boolean
    launchAtLogin: boolean
    quickEnabled: boolean
    quickShortcut: string
    /** False when another program already uses the shortcut. */
    quickShortcutActive: boolean
    /** The companion in the corner while another program is in front. */
    petEnabled: boolean
    petKind: 'logo' | 'cat' | 'owl' | 'robot' | 'custom'
    petSize: 'small' | 'medium' | 'large'
    petHideFullScreen: boolean
    petShortcut: string
    petShortcutActive: boolean
    /** The figure asks a saved word now and then. */
    petWords: boolean
    /** Takes the text selected in any program. */
    textEnabled: boolean
    textShortcut: string
    textShortcutActive: boolean
    /** The user's own picture as a data address, only when it is chosen. */
    petPicture: string | null
    snap: 'off' | 'single' | 'double'
    snapSensitivity: 'low' | 'medium' | 'high'
    /** Listens for the call the user taught, such as "Hey Hoolo". */
    callEnabled: boolean
    callSensitivity: 'low' | 'medium' | 'high'
  }

  /** Why the companion comes forward. */
  type PetCall = 'shortcut' | 'snap' | 'text' | 'word'

  type PetLayout = { open: boolean; left: boolean; above: boolean }

  /** What the Electron preload script offers; missing in a normal browser. */
  interface HooloDesktop {
    version: string
    /** The region chosen in Windows, such as TR; empty if unknown. */
    country: string
    windowControl(action: 'minimize' | 'maximize' | 'close'): void
    getConnection(): Promise<{ url: string; token: string }>
    openExternalUrl(url: string): Promise<boolean>
    getPreferences(): Promise<DesktopPreferences>
    setPreferences(changes: Partial<DesktopPreferences>): Promise<DesktopPreferences>
    setLanguage(language: 'tr' | 'en'): void
    chooseFile(kind: 'document' | 'backup' | 'google'): Promise<string | null>
    chooseFolder(): Promise<string | null>
    chooseBackupTarget(): Promise<string | null>
    saveText(filename: string, content: string): Promise<boolean>
    pathForFile(file: File): string
    openFolder(kind: 'data' | 'logs'): Promise<void>
    exportTechnicalLogs(): Promise<{ exported: boolean; path?: string }>
    /** `forget` also resets the choices kept outside the data folder. */
    restart(options?: { forget: boolean }): Promise<void>
    notify(title: string, body: string): void
    showMain(route?: string): void
    hideQuick(): void
    publishLive(state: object): void
    getLive(): Promise<object | null>
    onLive(listener: (state: object) => void): () => void
    askLive(action: 'talk' | 'stop' | 'mute' | 'share' | 'say', text?: string): void
    onLiveAction(listener: (action: string, text: string) => void): () => void
    callPet(by: 'snap' | 'word'): void
    onLocked(listener: (locked: boolean) => void): () => void
    onPetCalled(listener: (by: PetCall) => void): () => void
    openPet(options: { open: boolean; focus?: boolean; small?: boolean }): void
    onPetLayout(listener: (layout: PetLayout) => void): () => void
    movePet(phase: 'start' | 'move' | 'end'): void
    showPetMenu(): void
    setFullScreen(full: boolean): void
    allowPet(allowed: boolean): void
    /** False when the file is not a picture, null when nothing was chosen. */
    choosePetPicture(): Promise<boolean | null>
    onPreferences(listener: (preferences: DesktopPreferences) => void): () => void
    onNavigate(listener: (route: string) => void): () => void
    onQuickShown(listener: () => void): () => void
    onSeen(listener: (seen: boolean) => void): () => void
  }

  interface Window {
    hooloDesktop?: HooloDesktop
  }
}
