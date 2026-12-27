import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { isoDay, monthGrid } from './calendar'
import { Combobox } from './Combobox'
import { NumberInput, TagInput } from './controls'
import { DateInput, TimeInput } from './dates'
import { matching } from './matching'
import { Menu } from './Popover'

describe('suggestions', () => {
  const programs = ['Blokmatik', 'Not Defteri', 'Notion', 'İndirme Yöneticisi']

  it('puts names that start with the text first and ignores capitals and dots', () => {
    expect(matching(programs, 'not')).toEqual(['Not Defteri', 'Notion'])
    expect(matching(programs, 'indirme')).toEqual(['İndirme Yöneticisi'])
    expect(matching(programs, 'tik')).toEqual(['Blokmatik'])
  })

  it('is used with the arrow keys and Enter, and a form around it is not sent as well', () => {
    const onPick = vi.fn()
    const onSubmit = vi.fn((event) => event.preventDefault())
    function Example() {
      const [value, setValue] = useState('')
      return (
        <form onSubmit={onSubmit}>
          <Combobox
            value={value}
            options={programs}
            label="Uygulama"
            onChange={setValue}
            onPick={onPick}
          />
        </form>
      )
    }
    render(<Example />)
    const input = screen.getByRole('combobox', { name: 'Uygulama' })
    fireEvent.change(input, { target: { value: 'not' } })
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(fireEvent.keyDown(input, { key: 'Enter' })).toBe(false)
    expect(onPick).toHaveBeenCalledExactlyOnceWith('Notion')
    expect(input).toHaveValue('Notion')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})

describe('days and times', () => {
  it('shows whole weeks from Monday on', () => {
    const days = monthGrid(new Date(2026, 1, 14)).map(isoDay)
    expect(days).toHaveLength(42)
    expect(days[0]).toBe('2026-01-26')
    expect(days).toContain('2026-02-28')
  })

  it('chooses a day in the calendar but none before the first allowed one', async () => {
    const onChange = vi.fn()
    render(<DateInput value="2026-12-25" min="2026-12-20" label="Gün" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: /Gün/ }))
    const calendar = await screen.findByRole('dialog')
    expect(within(calendar).getByRole('button', { name: /^19 Aralık/ })).toBeDisabled()
    fireEvent.click(within(calendar).getByRole('button', { name: /^28 Aralık/ }))
    expect(onChange).toHaveBeenCalledExactlyOnceWith('2026-12-28')
  })

  it('changes hour and minute on their own', () => {
    const onChange = vi.fn()
    render(<TimeInput value="08:32" label="Alarm" onChange={onChange} />)
    fireEvent.change(screen.getByRole('combobox', { name: 'Alarm, saat' }), {
      target: { value: '23' },
    })
    expect(onChange).toHaveBeenLastCalledWith('23:32')
    fireEvent.change(screen.getByRole('combobox', { name: 'Alarm, dakika' }), {
      target: { value: '05' },
    })
    expect(onChange).toHaveBeenLastCalledWith('08:05')
  })
})

describe('numbers, labels and menus', () => {
  it('keeps a number inside its limits', () => {
    const onChange = vi.fn()
    render(<NumberInput value={10} min={5} max={60} step={5} label="Dakika" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: 'Dakika: artır' }))
    expect(onChange).toHaveBeenLastCalledWith(15)
    const input = screen.getByRole('textbox', { name: 'Dakika' })
    fireEvent.change(input, { target: { value: '900' } })
    fireEvent.blur(input)
    expect(onChange).toHaveBeenLastCalledWith(60)
  })

  it('adds labels once and removes them', () => {
    const onChange = vi.fn()
    render(<TagInput values={['Bitwarden']} label="Pencereler" onChange={onChange} />)
    const input = screen.getByRole('textbox', { name: 'Pencereler' })
    fireEvent.change(input, { target: { value: 'Bankam, bitwarden, Bankam' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onChange).toHaveBeenLastCalledWith(['Bitwarden', 'Bankam'])
    fireEvent.click(screen.getByRole('button', { name: 'Bitwarden: çıkar' }))
    expect(onChange).toHaveBeenLastCalledWith([])
  })

  it('runs a menu entry once and closes', async () => {
    const run = vi.fn()
    render(
      <Menu
        label="Seçenekler"
        items={[
          { label: 'Düzenle', icon: 'edit', run },
          { label: 'Sil', icon: 'trash', danger: true, run: vi.fn() },
        ]}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Seçenekler' }))
    const first = await screen.findByRole('menuitem', { name: 'Düzenle' })
    await waitFor(() => expect(first).toHaveFocus())
    fireEvent.click(first)
    expect(run).toHaveBeenCalledOnce()
    await waitFor(() => expect(screen.queryByRole('menuitem')).not.toBeInTheDocument())
  })
})
