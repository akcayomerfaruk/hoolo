import {
  appendFileSync,
  closeSync,
  existsSync,
  fstatSync,
  mkdirSync,
  openSync,
  readSync,
  renameSync,
  statSync,
} from 'node:fs'
import path from 'node:path'

const MAX_LOG_BYTES = 2_000_000
const EXPORTED_BYTES = 1_000_000

export class Logs {
  constructor(directory) {
    this.directory = directory
    this.shell = path.join(directory, 'electron-main.log')
    this.backend = path.join(directory, 'backend-process.log')
    this.events = path.join(directory, 'hoolo.jsonl')
    mkdirSync(directory, { recursive: true })
    for (const file of [this.shell, this.backend]) {
      // One older part is kept, so the logs cannot grow without end.
      if (existsSync(file) && statSync(file).size > MAX_LOG_BYTES) renameSync(file, `${file}.old`)
    }
  }

  write(message) {
    const text = message instanceof Error ? (message.stack ?? message.message) : message
    appendFileSync(this.shell, `${new Date().toISOString()} ${text}\n`, 'utf8')
  }

  tail(file) {
    if (!existsSync(file)) return ''
    const descriptor = openSync(file, 'r')
    try {
      const { size } = fstatSync(descriptor)
      const content = Buffer.alloc(Math.min(size, EXPORTED_BYTES))
      readSync(descriptor, content, 0, content.length, size - content.length)
      return content.toString('utf8')
    } finally {
      closeSync(descriptor)
    }
  }

  report({ version, empty }) {
    const part = (title, file) => `=== ${title} ===\n${this.tail(file) || empty}\n`
    return [
      `Hoolo ${version} · ${process.platform} ${process.arch} · ${new Date().toISOString()}\n`,
      part('ELECTRON', this.shell),
      part('BACKEND', this.backend),
      part('Hoolo', this.events),
    ].join('\n')
  }
}
