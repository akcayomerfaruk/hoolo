import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { test } from 'node:test'

import { isRunning, remove, startHoolo, waitUntilGone } from './hoolo.mjs'

test(
  'Hoolo opens, signs in to its backend and closes everything',
  { timeout: 80_000 },
  async () => {
    const hoolo = startHoolo()
    const result = await hoolo.reached()
    assert.equal(result.error, undefined)
    assert.equal(result.connected, true)
    assert.match(result.page, /onboarding/)
    assert.match(result.loaded_url, /^file:/)
    assert.ok(result.bridge >= 15)
    assert.equal(await hoolo.exited, 0)
    assert.equal(await waitUntilGone(result.backend_pid), true)
    const log = readFileSync(path.join(hoolo.folder, 'logs', 'electron-main.log'), 'utf8')
    assert.match(log, /backend ready/)
    assert.match(log, /backend stopped/)
    await remove(hoolo.folder)
  },
)

test('the backend does not outlive a crashed window', { timeout: 80_000 }, async () => {
  const hoolo = startHoolo({ HOOLO_PRODUCTION_SMOKE_HOLD_MS: '60000', HOOLO_PORT: '8642' })
  const { backend_pid: backend } = await hoolo.reached()
  assert.equal(isRunning(backend), true)
  spawnSync('taskkill', ['/F', '/PID', String(hoolo.child.pid)])
  await hoolo.exited
  assert.equal(await waitUntilGone(backend), true)
  await remove(hoolo.folder)
})
