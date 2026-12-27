import assert from 'node:assert/strict'
import { rmSync } from 'node:fs'
import { test } from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'

import { isRunning, openPage, remove, startHoolo, waitUntilGone } from './hoolo.mjs'

const DEBUG_PORT = 9341
const isMain = (url) => !/#(quick|pet)/.test(url)
const isPet = (url) => url.includes('#pet')
const isQuick = (url) => url.includes('#quick')

const press = (label) =>
  `[...document.querySelectorAll('button')].find(button => button.textContent.trim() === ${JSON.stringify(label)}).click() ?? true`

test(
  'background mode, quick window and restart work in the real app',
  { timeout: 90_000 },
  async (context) => {
    const hoolo = startHoolo({ HOOLO_PRODUCTION_SMOKE_HOLD_MS: '80000', HOOLO_PORT: '8643' }, [
      `--remote-debugging-port=${DEBUG_PORT}`,
      '--lang=tr',
    ])
    context.after(() => hoolo.child.kill())
    const { backend_pid: firstBackend } = await hoolo.reached()
    let main = await openPage(DEBUG_PORT, isMain)
    const words = await main.evaluate("document.documentElement.lang === 'tr'")
    const say = (turkish, english) => (words ? turkish : english)

    await main.evaluate(press(say('Kurulumu atla', 'Skip setup')))
    await main.until("document.querySelector('.navigation') !== null")

    // The page gets the bridge and nothing of Node.
    assert.deepEqual(
      await main.evaluate(
        '[typeof require, typeof process, typeof window.hooloDesktop.getConnection]',
      ),
      ['undefined', 'undefined', 'function'],
    )
    assert.equal(
      await main.evaluate(
        "window.hooloDesktop.openExternalUrl('file:///C:/Windows/System32/calc.exe')",
      ),
      false,
    )

    // The region comes from Windows; the user picks the city.
    assert.match(await main.evaluate('window.hooloDesktop.country'), /^([A-Z]{2})?$/)

    context.diagnostic('corner')
    // Hoolo is not in front during this test, so its companion is there.
    const pet = await openPage(DEBUG_PORT, isPet)
    await pet.until("document.querySelector('.pet-figure svg') !== null")
    // Endless movement kept the processor busy, even in a window nobody could see.
    assert.equal(
      await pet.evaluate(
        'document.getAnimations().filter(item => item.effect.getTiming().iterations === Infinity).length',
      ),
      0,
    )
    await main.until(
      "document.documentElement.classList.contains('is-away') && document.getAnimations().length === 0",
    )
    const closedSize = await pet.evaluate('[innerWidth, innerHeight]')
    assert.deepEqual(closedSize, [104, 104])
    await pet.evaluate('window.hooloDesktop.openPet({ open: true }) ?? true')
    await pet.until("document.querySelector('.pet-panel input') !== null")
    await pet.until('innerWidth === 360')
    await main.evaluate("window.hooloDesktop.setPreferences({ petKind: 'owl', petSize: 'large' })")
    await pet.until("document.querySelector('.pet-large .figure-beak') !== null")
    assert.equal(
      await main.evaluate(
        'window.hooloDesktop.choosePetPicture.length + window.hooloDesktop.getLive.length',
      ),
      0,
    )
    // Only the main window may say what the conversation is doing.
    await pet.evaluate("window.hooloDesktop.publishLive({ state: 'LISTENING' }) ?? true")
    assert.equal((await pet.evaluate('window.hooloDesktop.getLive()')).state, 'IDLE')
    await main.evaluate('window.hooloDesktop.setPreferences({ petEnabled: false })')
    await assert.rejects(pet.until('false'), /closed/)
    // While Hoolo clicks in another program it is there anyway: the user has to see that something works there.
    await main.evaluate(
      "window.hooloDesktop.publishLive({ state: 'IDLE', controlling: true }) ?? true",
    )
    const needed = await openPage(DEBUG_PORT, isPet)
    await needed.until(
      "document.querySelector('.pet-mark') !== null || document.querySelector('.pet-figure') !== null",
    )
    await main.evaluate(
      "window.hooloDesktop.publishLive({ state: 'IDLE', controlling: false }) ?? true",
    )
    await assert.rejects(needed.until('false'), /closed/)

    context.diagnostic('closing')
    // Closing the window keeps Hoolo running once the user has chosen that.
    const chosen = await main.evaluate(
      "window.hooloDesktop.setPreferences({ background: true, launchAtLogin: 'yes', other: 1 })",
    )
    assert.equal(chosen.background, true)
    assert.equal(chosen.launchAtLogin, false)
    await main.evaluate("window.hooloDesktop.windowControl('close') ?? true")
    await delay(1_000)
    assert.equal(isRunning(hoolo.child.pid), true)

    context.diagnostic('second start')
    // A second start hands over to the first one.
    const second = hoolo.run(['--quick'])
    assert.equal(await new Promise((resolve) => second.once('exit', resolve)), 0)
    const quick = await openPage(DEBUG_PORT, isQuick)
    await quick.until(
      `document.querySelector('.quick input')?.placeholder === ${JSON.stringify(say('Hoolo’ya sor…', 'Ask Hoolo…'))}`,
    )
    await quick.evaluate(`(() => {
    const field = document.querySelector('.quick input');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, 'Merhaba');
    field.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`)
    await quick.evaluate("document.querySelector('.quick form').requestSubmit() ?? true")
    await quick.until("document.querySelector('.quick .field-error') !== null")
    await main.evaluate("(location.hash = '#chat', true)")
    await main.until(
      "[...document.querySelectorAll('.message-user')].some(message => message.textContent.includes('Merhaba'))",
    )
    quick.close()

    context.diagnostic('restart')
    // Restarting brings back the same data with a new backend.
    rmSync(hoolo.marker)
    await main.evaluate('window.hooloDesktop.restart() ?? true').catch(() => undefined)
    await hoolo.exited
    assert.equal(await waitUntilGone(firstBackend), true)
    const { backend_pid: secondBackend, page } = await hoolo.reached()
    assert.notEqual(secondBackend, firstBackend)
    assert.equal(page, 'navigation')
    main = await openPage(DEBUG_PORT, isMain)
    assert.equal((await main.evaluate('window.hooloDesktop.getPreferences()')).background, true)

    await main.evaluate('window.hooloDesktop.setPreferences({ background: false })')
    await main.evaluate("window.hooloDesktop.windowControl('close') ?? true").catch(() => undefined)
    assert.equal(await waitUntilGone(secondBackend), true)
    await remove(hoolo.folder)
  },
)
