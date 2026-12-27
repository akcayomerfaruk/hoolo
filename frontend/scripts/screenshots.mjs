/**
 * README'deki görüntüleri gerçek uygulamadan yeniler.
 * Geçici bir klasör ve örnek veri kullanır; kişisel verilere ve Gemini'ye dokunmaz.
 */
import { execFile } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

import { openPage, remove, startHoolo } from '../tests/hoolo.mjs'

const run = promisify(execFile)
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const target = path.join(root, 'docs', 'screenshots')
const python = path.join(root, '.venv', 'Scripts', 'python.exe')

const day = (offset) => {
  const date = new Date()
  date.setDate(date.getDate() + offset)
  return date.toLocaleDateString('sv-SE')
}

const NOTES = [
  { kind: 'todo', title: 'Pay the electricity bill', due_on: day(0) },
  { kind: 'todo', title: 'Send the draft to Deniz', due_on: day(0) },
  { kind: 'todo', title: 'Return the library books', due_on: day(2) },
  { kind: 'todo', title: 'Plan the weekend trip', due_on: null },
  {
    kind: 'note',
    title: 'Ideas for the garden',
    content: 'Lavender by the wall, tomatoes in the sunny corner. Ask about a rain barrel.',
  },
  {
    kind: 'note',
    title: 'Biology lecture',
    content: 'Owls turn their heads up to 270 degrees because their eyes cannot move.',
  },
]

const WORDS = [
  ['serendipity', 'a happy accident', 'It was pure serendipity that we met.', 'Chrome'],
  ['to linger', 'to stay longer than needed', 'The smell of coffee lingered in the hall.', 'Word'],
  ['dusk', 'the time just before night', 'Owls start to hunt at dusk.', 'Chrome'],
  ['perch', 'a place where a bird rests', 'The owl returned to its perch.', 'Acrobat'],
].map(([term, meaning, sentence, source]) => ({ term, meaning, sentence, source, language: 'en' }))

const AUTOMATIONS = [
  {
    title: 'Good morning',
    trigger: { kind: 'schedule', time: '08:00', days: [0, 1, 2, 3, 4] },
    steps: [{ kind: 'briefing', items: ['greeting', 'weather', 'todos'] }],
  },
  {
    title: 'Work mode',
    trigger: { kind: 'manual' },
    steps: [
      { kind: 'open_app', name: 'Word' },
      { kind: 'notify', text: 'Time to focus' },
    ],
  },
  {
    title: 'Low battery',
    trigger: { kind: 'battery', below: 20 },
    steps: [{ kind: 'say', text: 'The battery is running low.' }],
  },
]

const CHAT = [
  ['user', 'What does “perch” mean in this sentence: “The owl returned to its perch.”'],
  [
    'assistant',
    'Here, **perch** is a noun: the branch or other place where a bird rests.\n\n- *The owl returned to its perch.* → It went back to its resting place.\n- As a verb: *A sparrow perched on the fence.*\n\nWould you like me to add it to your words?',
  ],
  ['user', 'Yes, please. And remind me to return the library books in two days.'],
  [
    'assistant',
    'Done. **Perch** is in your words, and “Return the library books” is on your to-do list.',
  ],
]

const INSERT_CHAT = `
import json, pathlib, sqlite3, sys
database = next(pathlib.Path(sys.argv[1]).rglob('hoolo.db'))
with sqlite3.connect(database) as connection:
    messages = json.loads(sys.argv[2])
    session = connection.execute(
        "INSERT INTO sessions (ended_at, summary, message_count) VALUES (CURRENT_TIMESTAMP, 'A word about owls', ?)",
        (len(messages),),
    ).lastrowid
    connection.executemany(
        'INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)',
        [(session, role, content) for role, content in messages],
    )
print(session)
`

const PORT = 8653
const DEBUG_PORT = 9353

const app = startHoolo({ HOOLO_PRODUCTION_SMOKE: '', HOOLO_PORT: String(PORT) }, [
  `--remote-debugging-port=${DEBUG_PORT}`,
  '--lang=en-US',
  '--force-device-scale-factor=1',
])

try {
  mkdirSync(target, { recursive: true })
  const page = await openPage(DEBUG_PORT, (url) => !/#(pet|quick)/.test(url))
  await page.until("document.querySelector('.onboarding, .navigation') !== null")

  // Uygulamanın kendi hizmetine ikinci bir bağlantı: örnek veriler bununla yazılır.
  await page.evaluate(`new Promise(async (resolve, reject) => {
    const { url, token } = await window.hooloDesktop.getConnection()
    const socket = (window.exampleSocket = new WebSocket(url))
    window.exampleAnswers = {}
    socket.onopen = () => socket.send(JSON.stringify({ type: 'auth', payload: { token } }))
    socket.onerror = () => reject(new Error('No connection to the service.'))
    socket.onmessage = (event) => {
      const message = JSON.parse(event.data)
      if (message.type === 'auth.ok') resolve(true)
      window.exampleAnswers[message.payload?.request_id]?.(message)
    }
  })`)
  let requests = 0
  const ask = async (type, payload) => {
    const id = `example-${++requests}`
    const message = JSON.stringify({ type, payload: { ...payload, request_id: id } })
    const answer = await page.evaluate(`new Promise((resolve) => {
      window.exampleAnswers[${JSON.stringify(id)}] = resolve
      window.exampleSocket.send(${JSON.stringify(message)})
    })`)
    if (/error|failed|invalid/.test(answer.type))
      throw new Error(`${type}: ${JSON.stringify(answer)}`)
    return answer.payload
  }

  await ask('settings.general.update', {
    language: 'en',
    onboarding_completed: true,
    default_country: 'GB',
    default_location: 'London',
    default_coordinates: '51.51,-0.13',
  })
  for (const note of NOTES) await ask('notes.create', note)
  for (const word of WORDS) await ask('words.create', word)
  const { automations } = await ask('automations.list', {})
  for (const { id } of automations) await ask('automations.delete', { automation_id: id })
  for (const automation of AUTOMATIONS) await ask('automations.save', { automation })
  await run(python, ['-X', 'utf8', '-I', '-c', INSERT_CHAT, app.folder, JSON.stringify(CHAT)])

  await page.evaluate("window.hooloDesktop.setPreferences({ petKind: 'owl' })")
  await page.call('Page.reload', {})
  await delay(1500)
  await page.until("document.querySelector('.navigation') !== null")

  // Bilgisayarda o an çalan şarkı veya video görüntüye girmez, karakter hareketsiz durur.
  await page.evaluate(`(() => {
    const style = new CSSStyleSheet()
    style.replaceSync('.player { display: none !important }')
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, style]
    return true
  })()`)
  await page.call('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: 'reduce' }],
  })

  const save = async (name, route, ready = 'true') => {
    await page.evaluate(`((location.hash = ${JSON.stringify(`#${route}`)}), true)`)
    await page.until(ready)
    await delay(900)
    const { data } = await page.call('Page.captureScreenshot', { format: 'png' })
    writeFileSync(path.join(target, `${name}.png`), Buffer.from(data, 'base64'))
    console.log(name)
  }

  await save('01-home', 'home', "document.querySelector('.weather-now, .weather .hint') !== null")
  await page.evaluate("((location.hash = '#chat'), true)")
  await page.until("document.querySelector('.session-open') !== null")
  await page.evaluate("(document.querySelector('.session-open').click(), true)")
  await save('02-chat', 'chat', "document.body.innerText.includes('on your to-do list')")
  await save('03-automations', 'automations')
  await save('04-notes', 'notes')
  await save('05-words', 'words')
  await save('06-companion', 'settings/companion')
} finally {
  await run('taskkill.exe', ['/PID', String(app.child.pid), '/T', '/F']).catch(() => undefined)
  await app.exited
  await remove(app.folder)
}
