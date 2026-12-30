import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { App } from './App'
import { client } from './core/client'
import { navigate } from './core/route'
import { chatStore } from './features/chat/store'
import { toolStore } from './features/approvals/store'
import { settingsStore } from './features/settings/store'
import { FakeBackend, fakeDesktop, general } from './test/backend'
import { toastStore } from './ui/feedback'
import { loadWindows } from './test/windows'

beforeAll(loadWindows)

let backend: FakeBackend
let desktop: HooloDesktop

const openHoolo = async () => {
  render(<App />)
  await screen.findByRole('navigation', { name: 'Bölümler' })
}

const write = (text: string) => {
  const field = screen.getByRole('textbox', { name: 'Mesaj' })
  fireEvent.change(field, { target: { value: text } })
  fireEvent.keyDown(field, { key: 'Enter' })
}

beforeEach(() => {
  backend = new FakeBackend().install()
  desktop = fakeDesktop()
  window.hooloDesktop = desktop
  navigate('chat')
})

afterEach(() => {
  client.stop()
  for (const store of [chatStore, toolStore, settingsStore, toastStore]) store.reset()
})

describe('conversation', () => {
  it('sends a question and shows the answer', async () => {
    await openHoolo()
    await screen.findByText('Bugün ne yapalım?')
    write('Merhaba')
    expect(await screen.findByText('Merhaba')).toBeVisible()
    expect(backend.last('message.user')).toMatchObject({ content: 'Merhaba', document_ids: [] })
    expect(screen.getByRole('status', { name: 'Hoolo düşünüyor' })).toBeInTheDocument()
    act(() => {
      backend.emit('message.assistant', { content: 'Sana da **merhaba**', session_id: 1 })
      backend.emit('agent.state_changed', { state: 'PAUSED' })
    })
    expect((await screen.findByText('merhaba')).tagName).toBe('STRONG')
    expect(screen.queryByRole('status', { name: 'Hoolo düşünüyor' })).not.toBeInTheDocument()
  })

  it('shows an answer while it is written and keeps it when it is stopped', async () => {
    await openHoolo()
    await screen.findByText('Bugün ne yapalım?')
    write('Say')
    await screen.findByText('Say')
    act(() => backend.emit('agent.state_changed', { state: 'THINKING' }))
    act(() => backend.emit('message.partial', { content: 'Bir', session_id: 1 }))
    expect(await screen.findByText('Bir')).toBeVisible()
    act(() => backend.emit('message.partial', { content: 'Başka sohbet', session_id: 99 }))
    act(() => backend.emit('message.partial', { content: 'Bir iki', session_id: 1 }))
    expect(await screen.findByText('Bir iki')).toBeVisible()
    expect(screen.queryByText('Başka sohbet')).not.toBeInTheDocument()
    act(() => {
      backend.emit('message.assistant', { content: 'Bir iki', session_id: 1, interrupted: true })
      backend.emit('agent.state_changed', { state: 'PAUSED' })
    })
    expect(screen.getAllByText('Bir iki')).toHaveLength(1)
    expect(chatStore.get().partial).toBe('')
  })

  it('continues an earlier conversation when the user writes in it', async () => {
    await openHoolo()
    fireEvent.click(await screen.findByText('Kapadokya'))
    await screen.findByText('Göreme')
    write('Devam et')
    await waitFor(() => expect(backend.last('message.user')).toMatchObject({ content: 'Devam et' }))
    const order = backend.sent.map((message) => message.type)
    expect(order.indexOf('conversation.resume')).toBeLessThan(order.indexOf('message.user'))
  })

  it('shows questions typed in the quick window but not its own twice', async () => {
    await openHoolo()
    await screen.findByText('Bugün ne yapalım?')
    write('Buradan')
    await waitFor(() => expect(backend.last('message.user')).toBeDefined())
    act(() => {
      backend.emit('message.user', { source: 'ui', ...backend.last('message.user') })
      backend.emit('message.user', { source: 'ui', content: 'Hızlı pencereden', origin: 'other' })
    })
    expect(await screen.findByText('Hızlı pencereden')).toBeVisible()
    expect(screen.getAllByText('Buradan')).toHaveLength(1)
  })

  it('does not lose the question when the connection is gone', async () => {
    await openHoolo()
    await screen.findByText('Bugün ne yapalım?')
    fireEvent.change(screen.getByRole('textbox', { name: 'Mesaj' }), {
      target: { value: 'Önemli' },
    })
    act(() => backend.socket.end())
    expect(await screen.findByText('Yeniden bağlanılıyor…')).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Mesaj' })).toHaveValue('Önemli')
  })

  it('attaches a file before it is asked about', async () => {
    desktop.chooseFile = vi.fn(async () => 'C:\\Belgeler\\rapor.pdf')
    backend.answers['documents.add'] = {
      document: { id: 'doc-1', name: 'rapor.pdf', characters: 10 },
    }
    await openHoolo()
    fireEvent.click(await screen.findByRole('button', { name: 'Dosya ekle' }))
    await screen.findByRole('button', { name: 'rapor.pdf dosyasını çıkar' })
    await waitFor(() => expect(chatStore.get().attachments[0]?.id).toBe('doc-1'))
    write('Özetle')
    await waitFor(() =>
      expect(backend.last('message.user')).toMatchObject({
        content: 'Özetle',
        document_ids: ['doc-1'],
      }),
    )
  })

  it('opens links in the browser and never loads pictures from the web', async () => {
    await openHoolo()
    await screen.findByText('Bugün ne yapalım?')
    act(() =>
      backend.emit('message.assistant', {
        content:
          '[Kaynak](https://example.com) ![izleyici](https://example.com/a.png) [kötü](javascript:alert(1))',
        session_id: 1,
      }),
    )
    fireEvent.click(await screen.findByRole('link', { name: 'Kaynak' }))
    expect(desktop.openExternalUrl).toHaveBeenCalledWith('https://example.com')
    expect(screen.queryByRole('img', { name: 'izleyici' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'kötü' })).not.toBeInTheDocument()
  })

  it('asks before deleting a conversation', async () => {
    backend.answers['conversation.history.delete'] = {}
    await openHoolo()
    fireEvent.click(await screen.findByRole('button', { name: 'Kapadokya: seçenekler' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Sohbeti sil' }))
    expect(backend.last('conversation.history.delete')).toBeUndefined()
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Sil' }))
    await waitFor(() =>
      expect(backend.last('conversation.history.delete')).toMatchObject({ session_id: 2 }),
    )
  })
})

describe('permissions', () => {
  const ask = () =>
    act(() =>
      backend.emit('tool.approval.requested', {
        request_id: 'r1',
        tool_name: 'file_move',
        risk: 'write',
        summary: '3 dosya taşınacak.',
        timeout_seconds: 60,
      }),
    )

  it('starts on "deny" and sends the answer once', async () => {
    backend.answers['tool.approval.respond'] = {}
    await openHoolo()
    ask()
    const dialog = await screen.findByRole('alertdialog', { name: 'Hoolo izin istiyor' })
    expect(within(dialog).getByText('3 dosya taşınacak.')).toBeVisible()
    expect(within(dialog).getByRole('button', { name: 'Reddet' })).toHaveFocus()
    expect(desktop.notify).toHaveBeenCalledWith('Hoolo', '3 dosya taşınacak.')
    fireEvent.click(within(dialog).getByRole('button', { name: 'İzin ver' }))
    await waitFor(() =>
      expect(backend.last('tool.approval.respond')).toMatchObject({
        request_id: 'r1',
        approved: true,
      }),
    )
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  it('cannot be waved away with Escape and closes when the time is over', async () => {
    await openHoolo()
    ask()
    const dialog = await screen.findByRole('alertdialog')
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    act(() => backend.emit('tool.approval.resolved', { request_id: 'r1', approved: false }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })
})

describe('setup and settings', () => {
  it('leads through the setup on the first start', async () => {
    backend.answers['settings.general.get'] = {
      general: { ...general, onboarding_completed: false },
    }
    render(<App />)
    await screen.findByRole('heading', { name: 'Hoolo’ya hoş geldin' })
    expect(screen.queryByRole('navigation', { name: 'Bölümler' })).not.toBeInTheDocument()
    for (let step = 0; step < 4; step += 1)
      fireEvent.click(screen.getByRole('button', { name: 'Devam' }))
    fireEvent.click(screen.getByRole('button', { name: 'Hoolo’yu kullanmaya başla' }))
    await screen.findByRole('navigation', { name: 'Bölümler' })
    expect(backend.last('settings.general.update')).toMatchObject({ onboarding_completed: true })
  })

  it('changes every text with the language', async () => {
    await openHoolo()
    fireEvent.click(screen.getByRole('button', { name: 'Ayarlar' }))
    fireEvent.click(await screen.findByRole('button', { name: 'English' }))
    await screen.findByRole('navigation', { name: 'Sections' })
    expect(desktop.setLanguage).toHaveBeenLastCalledWith('en')
    // Texts written by the backend are asked for again.
    expect(
      backend.sent.filter((message) => message.type === 'automations.list').length,
    ).toBeGreaterThan(1)
  })

  it('never sends the word for deleting everything without it being typed', async () => {
    backend.answers['data.summary'] = {
      folder: 'C:\\x',
      version: '1.0.0',
      database: 1,
      backups: 1,
      models: 1,
    }
    backend.answers['data.erase'] = { $type: 'data.erase.ready' }
    navigate('settings/data')
    await openHoolo()
    fireEvent.click(await screen.findByRole('button', { name: 'Tüm verilerimi sil' }))
    const dialog = await screen.findByRole('alertdialog')
    const confirm = within(dialog).getByRole('button', { name: 'Tüm verilerimi sil' })
    expect(confirm).toBeDisabled()
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'sil' } })
    fireEvent.click(confirm)
    await waitFor(() => expect(desktop.restart).toHaveBeenCalledWith({ forget: true }))
    expect(backend.last('data.erase')).toMatchObject({ confirmation: 'ERASE' })
  })

  it('opens every page and settings section without an error', async () => {
    const complaint = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    Object.assign(backend.answers, {
      'computer.status': {
        volume: { level: 40, muted: false },
        brightness: null,
        layouts: [],
        file_operations: [],
        clipboard_history: false,
      },
      'data.summary': { folder: 'C:\\x', version: '1.0.0', database: 1, backups: 1, models: 1 },
      'memory.list': { facts: [] },
    })
    await openHoolo()
    for (const target of [
      'home',
      'words/review',
      'automations',
      'computer',
      'notes',
      'activity',
      'live',
      ...['general', 'ai', 'voice', 'appearance', 'accounts', 'privacy', 'data', 'about'].map(
        (section) => `settings/${section}`,
      ),
    ]) {
      act(() => navigate(target))
      expect((await screen.findAllByRole('heading')).length, target).toBeGreaterThan(0)
      expect(screen.queryByText('Bir şeyler ters gitti'), target).not.toBeInTheDocument()
    }
    expect(complaint.mock.calls.map((call) => String(call[0]))).toEqual([])
  })

  it('does not claim that something is missing while it is still being read', async () => {
    const answer = backend.answers['computer.status']
    delete backend.answers['computer.status']
    await openHoolo()
    act(() => navigate('computer'))
    await waitFor(() => expect(backend.last('computer.status')).toBeDefined())
    expect(screen.queryByText('Ses çıkışı bulunamadı.')).toBeNull()
    // The next answer fills the page, also after a lost connection.
    backend.answers['computer.status'] = answer
    act(() => client.refresh())
    expect(await screen.findByRole('slider', { name: 'Ses düzeyi' })).toBeDefined()
  })

  it('goes to a page with the keyboard', async () => {
    await openHoolo()
    fireEvent.keyDown(window, { key: '5', ctrlKey: true })
    await screen.findByRole('heading', { name: 'Notlar' })
    fireEvent.keyDown(window, { key: ',', ctrlKey: true })
    await screen.findByRole('heading', { name: 'Genel' })
  })
})
