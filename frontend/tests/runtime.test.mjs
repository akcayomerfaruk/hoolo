import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { after, test } from 'node:test'

import { DEFAULT_PREFERENCES, mergePreferences, Preferences } from '../electron/preferences.mjs'
import {
  accelerator,
  canRestartBackend,
  findPort,
  petLayout,
  requestedPort,
  safeFilename,
  webAddress,
} from '../electron/runtime.mjs'
import { languages, textsFor } from '../electron/texts.mjs'

const folders = []
const temporaryFolder = () => {
  folders.push(mkdtempSync(path.join(tmpdir(), 'hoolo-test-')))
  return folders.at(-1)
}
after(() => folders.forEach((folder) => rmSync(folder, { recursive: true, force: true })))

test('a crashing backend is restarted twice a minute at most', () => {
  const now = 100_000
  assert.deepEqual(canRestartBackend({ attempts: [90_000], now }), {
    allowed: true,
    attempts: [90_000],
  })
  assert.equal(canRestartBackend({ attempts: [80_000, 90_000], now }).allowed, false)
  assert.deepEqual(canRestartBackend({ attempts: [1, 90_000], now }), {
    allowed: true,
    attempts: [90_000],
  })
})

test('another port is used when the usual one is taken', async () => {
  const other = createServer()
  await new Promise((resolve) => other.listen(0, '127.0.0.1', resolve))
  const taken = other.address().port
  const found = await findPort(taken)
  assert.notEqual(found, taken)
  other.close()
  assert.equal(requestedPort('8600'), 8600)
  assert.equal(requestedPort('80'), 8555)
  assert.equal(requestedPort(undefined), 8555)
})

test('only ordinary web pages can be opened', () => {
  assert.equal(webAddress('https://example.com/a?b=1'), 'https://example.com/a?b=1')
  for (const refused of [
    'file:///C:/Windows/System32/calc.exe',
    'javascript:alert(1)',
    'ms-settings:privacy',
    'example',
    '',
    null,
    `https://a.b/${'x'.repeat(3000)}`,
  ]) {
    assert.equal(webAddress(refused), null)
  }
})

test('keys from the settings are written the way Windows expects', () => {
  assert.equal(accelerator('Ctrl+Shift+Space'), 'Ctrl+Shift+Space')
  assert.equal(accelerator('Ctrl+ArrowUp'), 'Ctrl+Up')
  assert.equal(accelerator('Ctrl++'), 'Ctrl+Plus')
  assert.equal(accelerator('F9'), 'F9')
})

test('a suggested file name never contains a folder', () => {
  assert.equal(safeFilename('..\\..\\Windows\\a:b?.md'), 'Windows a b .md')
  assert.equal(safeFilename('Kapadokya gezi planı.md'), 'Kapadokya gezi planı.md')
  assert.equal(safeFilename('...'), 'Hoolo.txt')
})

test('preferences keep valid choices and survive a damaged file', () => {
  const folder = temporaryFolder()
  const preferences = new Preferences(folder, 'de')
  assert.equal(preferences.values.language, 'en')
  assert.equal(preferences.values.background, false)
  preferences.update({
    background: true,
    quickShortcut: 'Ctrl+Alt+N',
    unknown: 1,
    launchAtLogin: 'yes',
  })
  assert.deepEqual(new Preferences(folder, 'tr').values, {
    ...DEFAULT_PREFERENCES,
    language: 'en',
    background: true,
    quickShortcut: 'Ctrl+Alt+N',
  })
  assert.equal(
    'unknown' in JSON.parse(readFileSync(path.join(folder, 'preferences.json'), 'utf8')),
    false,
  )

  writeFileSync(path.join(folder, 'preferences.json'), '{"background": tr', 'utf8')
  assert.equal(new Preferences(folder, 'tr').values.background, false)
  preferences.forget()
  assert.equal(preferences.values.background, false)
})

test('a shortcut without a modifier key is refused', () => {
  for (const quickShortcut of ['a', 'Space', '', 5, 'Ctrl+']) {
    assert.equal(
      mergePreferences(DEFAULT_PREFERENCES, { quickShortcut }).quickShortcut,
      DEFAULT_PREFERENCES.quickShortcut,
    )
  }
})

test('every system text exists in both languages', () => {
  const [first, ...others] = languages.map((language) => Object.keys(textsFor(language)).sort())
  for (const keys of others) assert.deepEqual(keys, first)
})

test('the companion stays inside the screen and its panel opens towards the middle', () => {
  const workArea = { x: 0, y: 0, width: 1920, height: 1040 }
  const at = (place, open = false) => petLayout({ place, size: 'medium', open, workArea })

  // Nobody has moved it yet: bottom right.
  assert.deepEqual(at(null).bounds, { x: 1816, y: 936, width: 104, height: 104 })
  assert.deepEqual(at({ x: 90_000, y: -500 }).middle, { x: 1868, y: 52 })

  for (const place of [
    null,
    { x: 10, y: 10 },
    { x: 960, y: 500 },
    { x: 1_900, y: 30 },
    { x: 5, y: 1_000 },
  ]) {
    const closed = at(place)
    const { middle, left, above, bounds } = at(place, true)
    assert.deepEqual(middle, closed.middle, 'opening does not move the figure')
    assert.ok(
      bounds.x >= 0 &&
        bounds.y >= 0 &&
        bounds.x + bounds.width <= 1920 &&
        bounds.y + bounds.height <= 1040,
      JSON.stringify(bounds),
    )
    // The figure is drawn in the corner of the window that the page is told about.
    assert.equal(left ? bounds.x + bounds.width - 52 : bounds.x + 52, middle.x)
    assert.equal(above ? bounds.y + bounds.height - 52 : bounds.y + 52, middle.y)
  }
})

test('the panel fits a second, very small screen', () => {
  const workArea = { x: -800, y: 100, width: 800, height: 440 }
  const { bounds } = petLayout({ place: { x: -20, y: 330 }, size: 'large', open: true, workArea })
  assert.ok(
    bounds.y >= 100 && bounds.y + bounds.height <= 540 && bounds.x + bounds.width <= 0,
    JSON.stringify(bounds),
  )
})

test('the companion only takes choices it knows', () => {
  const wrong = {
    petKind: 'dragon',
    petSize: 'huge',
    petPlace: { x: 'a', y: 1 },
    petEnabled: 1,
    petShortcut: 'A',
    snap: true,
    snapSensitivity: '',
  }
  assert.deepEqual(mergePreferences(DEFAULT_PREFERENCES, wrong), DEFAULT_PREFERENCES)
  assert.equal(DEFAULT_PREFERENCES.snap, 'off')
  assert.deepEqual(mergePreferences(DEFAULT_PREFERENCES, { petPlace: { x: -40, y: 7 } }).petPlace, {
    x: -40,
    y: 7,
  })
})
