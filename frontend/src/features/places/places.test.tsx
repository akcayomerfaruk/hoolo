import { readFileSync } from 'node:fs'

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'

import { search, searchable } from '../../ui/choices'
import { SearchSelect } from '../../ui/SearchSelect'
import { citiesOf, countriesOf, parsePlaces } from './places'

const places = parsePlaces(readFileSync('src/features/places/cities.txt', 'utf8'))
const turkey = citiesOf(places, 'TR', 'tr')
const find = (country: string, text: string, language: 'tr' | 'en' = 'tr') =>
  search(searchable(citiesOf(places, country, language)), text)[0]

it('has every province of Turkey first and the districts after them', () => {
  const provinces = search(searchable(turkey), '')
  expect(provinces).toHaveLength(81)
  expect(provinces.every((city) => !city.hint)).toBe(true)
  expect(turkey.slice(0, 81)).toEqual(provinces)
  expect(provinces.slice(0, 4).map((city) => city.label)).toEqual([
    'Adana',
    'Adıyaman',
    'Afyonkarahisar',
    'Ağrı',
  ])
  expect(provinces.at(-1)?.label).toBe('Zonguldak')
  expect(provinces.map((city) => city.label)).toEqual(
    expect.arrayContaining([
      'İstanbul',
      'Hatay',
      'Kocaeli',
      'Sakarya',
      'Şırnak',
      'Iğdır',
      'Hakkari',
    ]),
  )
  expect(turkey.find((city) => city.label === 'Kadıköy')).toMatchObject({
    hint: 'İstanbul',
    coordinates: '40.98,29.08',
  })
  expect(turkey.length).toBeGreaterThan(980)
  expect(turkey.filter((city) => /İlçesi|Province/.test(city.label + city.hint))).toEqual([])
})

it('finds places without Turkish letters, in part and by their other names', () => {
  expect(find('TR', 'sanliurfa')?.label).toBe('Şanlıurfa')
  expect(find('TR', 'IZMIR')?.label).toBe('İzmir')
  expect(find('TR', 'ist')?.label).toBe('İstanbul')
  expect(find('TR', 'kadiköy')).toMatchObject({ label: 'Kadıköy', hint: 'İstanbul' })
  expect(find('FR', 'paris')?.label).toBe('Paris')
  expect(find('US', 'ewa')?.label).toContain('Ewa')
  expect(find('US', "coeur d'")?.label).toContain('Coeur d')
  expect(citiesOf(places, 'US', 'tr')[0]?.label).toBe('Aberdeen')
  expect(find('GB', 'londra')?.label).toBe('Londra')
  expect(find('GB', 'london')?.label).toBe('Londra')
  expect(find('GB', 'londra', 'en')?.label).toBe('London')
  expect(find('DE', 'munch')?.label).toBe('Münih')
})

it('gives every country a name and every city a position', () => {
  const countries = countriesOf(places, 'tr')
  expect(countries.length).toBeGreaterThan(230)
  expect(search(searchable(countries), '')).toEqual(countries)
  expect(countries.map((country) => country.label)).toEqual(
    countries.map((country) => country.label).sort(new Intl.Collator('tr').compare),
  )
  expect(search(searchable(countries), 'germany')[0]?.label).toBe('Almanya')
  expect(search(searchable(countries), 'turkey')[0]?.id).toBe('TR')
  const named = (text: string) =>
    search(searchable(countries), text).map((country) => country.label)
  expect(named('z')).toEqual(['Zambiya', 'Zimbabve'])
  expect(named('zelanda')).toEqual(['Yeni Zelanda'])
  expect(named('i').every((name) => /^[Iİ]/.test(name))).toBe(true)
  for (const { id } of countries) {
    const cities = citiesOf(places, id, 'tr')
    expect(cities.length, id).toBeGreaterThan(0)
    expect(
      cities.every((city) => /^-?\d+\.\d\d,-?\d+\.\d\d$/.test(city.coordinates)),
      id,
    ).toBe(true)
  }
})

it('chooses with the keyboard and says when nothing was found', async () => {
  const choose = vi.fn()
  render(
    <SearchSelect
      label="Şehir"
      value=""
      choices={turkey}
      placeholder="Şehrini seç"
      searchLabel="Ara"
      nothing="Yok"
      onChange={choose}
    />,
  )
  const button = screen.getByRole('button', { name: 'Şehir: Şehrini seç' })
  fireEvent.click(button)
  const field = await screen.findByRole('combobox', { hidden: true })
  const options = () =>
    within(screen.getByRole('listbox', { hidden: true })).queryAllByRole('option', { hidden: true })
  // Only the rows near the visible ones exist, but the list tells how long it is.
  expect(options()).toHaveLength(30)
  expect(options()[0]?.getAttribute('aria-setsize')).toBe('81')
  fireEvent.change(field, { target: { value: 'zzz' } })
  expect(options()).toHaveLength(0)
  expect(screen.getByText('Yok')).toBeTruthy()
  fireEvent.change(field, { target: { value: 'kars' } })
  fireEvent.keyDown(field, { key: 'ArrowDown' })
  fireEvent.keyDown(field, { key: 'ArrowUp' })
  fireEvent.keyDown(field, { key: 'Enter' })
  await waitFor(() =>
    expect(choose).toHaveBeenCalledWith(expect.objectContaining({ label: 'Kars' })),
  )
})

it('works the same in a country with thousands of cities', async () => {
  const cities = citiesOf(places, 'US', 'tr')
  render(
    <SearchSelect
      label="Şehir"
      value="Aberdeen"
      chosen="Aberdeen|Washington"
      choices={cities}
      placeholder="Şehrini seç"
      searchLabel="Ara"
      nothing="Yok"
      onChange={vi.fn()}
    />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Şehir: Aberdeen' }))
  const field = await screen.findByRole('combobox', { hidden: true })
  const chosen = () => screen.getByRole('option', { hidden: true, selected: true })
  // Other states have an Aberdeen too.
  await waitFor(() => expect(chosen().textContent).toBe('AberdeenWashington'))
  expect(chosen().getAttribute('aria-setsize')).toBe(String(cities.length))
  fireEvent.keyDown(field, { key: 'ArrowDown' })
  expect(chosen().textContent).toContain(
    cities[cities.findIndex((city) => city.id === 'Aberdeen|Washington') + 1]?.label,
  )
  fireEvent.change(field, { target: { value: 'z' } })
  expect(
    screen
      .getAllByRole('option', { hidden: true })
      .every((option) => option.textContent?.startsWith('Z')),
  ).toBe(true)
})
