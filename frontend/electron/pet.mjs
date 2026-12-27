/** The companion that stays in the corner while the user works in other programs. */
import { Menu, nativeImage, screen } from 'electron'
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { PET_KINDS, PET_SIZES } from './preferences.mjs'
import { petLayout } from './runtime.mjs'
import { createPetWindow } from './windows.mjs'

const SETTLE_MS = 250
const HOUR_MS = 3_600_000
const PICTURE_SIDE = 256

export class Pet {
  #options
  #window = null
  #open = false
  #small = false
  #drag = null
  #settle
  #sleepUntil = 0
  #wake
  /** The user has finished the setup, no film fills the screen, and Hoolo itself is not in front. */
  #allowed = false
  #fullScreen = false
  /** While Hoolo works in another program there is always a sign of it. */
  #needed = false

  /** `hidden` is for tests: everything works, but nothing appears on the screen. */
  constructor({
    preferences,
    mainWindow,
    showMain,
    act,
    change,
    text,
    production,
    directory,
    hidden,
  }) {
    this.#options = { preferences, mainWindow, showMain, act, change, text, production, hidden }
    this.pictureFile = path.join(directory, 'pet.png')
  }

  get window() {
    return this.#window && !this.#window.isDestroyed() ? this.#window : null
  }

  get #values() {
    return this.#options.preferences.values
  }

  // ── When it is there ────────────────────────────────────────────────────

  /** Windows reports leaving one window and entering the next separately, so wait a moment. */
  update() {
    clearTimeout(this.#settle)
    this.#settle = setTimeout(() => this.#apply(), SETTLE_MS)
  }

  allow(allowed) {
    this.#allowed = allowed === true
    this.update()
  }

  setFullScreen(full) {
    if (this.#fullScreen === (full === true)) return
    this.#fullScreen = full === true
    this.update()
  }

  setNeeded(needed) {
    if (this.#needed === needed) return
    this.#needed = needed
    this.update()
  }

  get #wanted() {
    const main = this.#options.mainWindow()
    if (!main || !this.#allowed) return false
    if (main.isVisible() && !main.isMinimized() && main.isFocused()) return false
    if (this.#needed) return true
    if (!this.#values.petEnabled || Date.now() < this.#sleepUntil) return false
    return this.#open || !(this.#fullScreen && this.#values.petHideFullScreen)
  }

  #apply() {
    if (!this.#wanted) {
      this.#open = false
      if (!this.#values.petEnabled) this.window?.destroy()
      else if (this.window) {
        this.#arrange()
        this.window.setFocusable(false)
        this.window.hide()
      }
      return
    }
    this.#ensure()
    this.#arrange()
    if (!this.#options.hidden && !this.window.isVisible()) this.window.showInactive()
  }

  #ensure() {
    if (this.window) return
    this.#window = createPetWindow({
      production: this.#options.production,
      bounds: this.#layout().bounds,
    })
    // Above the taskbar and other windows that also want to be on top.
    this.#window.setAlwaysOnTop(true, 'pop-up-menu')
    this.#window.webContents.on('did-finish-load', () => this.#tellLayout())
    this.#window.webContents.on('render-process-gone', () => this.#window?.destroy())
  }

  close() {
    clearTimeout(this.#settle)
    clearTimeout(this.#wake)
    this.window?.destroy()
  }

  // ── Where it is ─────────────────────────────────────────────────────────

  #layout() {
    const { petPlace, petSize } = this.#values
    const { workArea } = petPlace
      ? screen.getDisplayNearestPoint(petPlace)
      : screen.getPrimaryDisplay()
    return petLayout({
      place: petPlace,
      size: petSize,
      open: this.#open,
      small: this.#small,
      workArea,
    })
  }

  #arrange() {
    this.window?.setBounds(this.#layout().bounds)
    this.#tellLayout()
  }

  #tellLayout() {
    const { left, above } = this.#layout()
    this.window?.webContents.send('hoolo:pet-layout', { open: this.#open, left, above })
  }

  /** The page only says that the figure is held; where the mouse is, is read here. */
  move(phase) {
    const cursor = screen.getCursorScreenPoint()
    if (phase === 'start') {
      const { middle } = this.#layout()
      this.#drag = { x: middle.x - cursor.x, y: middle.y - cursor.y }
    } else if (this.#drag) {
      this.#options.preferences.hold({
        petPlace: { x: cursor.x + this.#drag.x, y: cursor.y + this.#drag.y },
      })
      this.#arrange()
      if (phase === 'end') {
        this.#drag = null
        this.#options.preferences.update({ petPlace: this.#layout().middle })
      }
    }
  }

  /** `focus` takes the keyboard; when the user only speaks, their own program keeps it. */
  open({ open, focus = false, small = false }) {
    this.#open = open === true
    this.#small = small === true
    // In front of Hoolo itself, or while hidden by the user, nothing may pop up.
    if (this.#open && !this.#wanted) this.#open = false
    const { window } = this
    if (!window) return
    this.#arrange()
    if (this.#options.hidden) return
    window.setFocusable(this.#open)
    window.setSkipTaskbar(true)
    if (this.#open) {
      window.showInactive()
      if (focus) window.focus()
    }
    this.update()
  }

  /** The shortcut or a snap: greet the user where they are working. */
  call(by) {
    if (!this.#allowed) return
    const main = this.#options.mainWindow()
    const isInFront = main?.isVisible() && main.isFocused()
    // Text is taken from other programs; in Hoolo itself it can be changed right there.
    if (by === 'text' && isInFront) return
    // A word is only asked where the figure already stands and is not in use.
    if (
      by === 'word' &&
      (this.#open || !(this.#options.hidden ? this.#wanted : this.window?.isVisible()))
    )
      return
    if (!this.#values.petEnabled || isInFront) {
      this.#options.showMain('live')
      if (by === 'snap') this.#options.act('talk')
      return
    }
    this.#sleepUntil = 0
    this.#ensure()
    const { webContents } = this.window
    const tell = () => webContents.send('hoolo:pet-called', by)
    if (webContents.isLoading()) webContents.once('did-finish-load', () => setTimeout(tell, 300))
    else tell()
  }

  // ── Its menu and picture ────────────────────────────────────────────────

  menu() {
    const { change, showMain, act, text } = this.#options
    const words = text()
    const { petKind, petSize, snap } = this.#values
    const pick = (names, current, key, labels) =>
      names.map((value, index) => ({
        label: labels[index],
        type: 'radio',
        checked: value === current,
        click: () => change({ [key]: value }),
      }))
    const kinds = PET_KINDS.filter((kind) => kind !== 'custom' || existsSync(this.pictureFile))
    Menu.buildFromTemplate([
      { label: words.open, click: () => showMain() },
      { label: words.talk, click: () => act('talk') },
      { type: 'separator' },
      {
        label: words.petKind,
        submenu: pick(
          kinds,
          petKind,
          'petKind',
          kinds.map((kind) => words.petKinds[kind]),
        ),
      },
      {
        label: words.petSize,
        submenu: pick(
          PET_SIZES,
          petSize,
          'petSize',
          PET_SIZES.map((size) => words.petSizes[size]),
        ),
      },
      {
        label: words.snap,
        submenu: pick(
          ['off', 'single', 'double'],
          snap,
          'snap',
          ['off', 'single', 'double'].map((mode) => words.snaps[mode]),
        ),
      },
      { type: 'separator' },
      { label: words.petSleep, click: () => this.#sleep() },
      { label: words.petOff, click: () => change({ petEnabled: false }) },
    ]).popup({ window: this.window })
  }

  #sleep() {
    this.#sleepUntil = Date.now() + HOUR_MS
    clearTimeout(this.#wake)
    this.#wake = setTimeout(() => this.update(), HOUR_MS + 1_000)
    this.update()
  }

  /** A small copy is kept, so the original may be moved or deleted. */
  savePicture(file) {
    const picture = nativeImage.createFromPath(file)
    if (picture.isEmpty()) return false
    const { width, height } = picture.getSize()
    const scale = Math.min(1, PICTURE_SIDE / Math.max(width, height))
    writeFileSync(
      this.pictureFile,
      picture
        .resize({
          width: Math.max(1, Math.round(width * scale)),
          height: Math.max(1, Math.round(height * scale)),
          quality: 'best',
        })
        .toPNG(),
    )
    return true
  }

  get picture() {
    return existsSync(this.pictureFile)
      ? `data:image/png;base64,${readFileSync(this.pictureFile).toString('base64')}`
      : null
  }

  forgetPicture() {
    rmSync(this.pictureFile, { force: true })
  }
}
