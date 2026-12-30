import type { Language } from '../../core/types'
import type { Choice } from '../../ui/choices'

export type City = Choice & { hint: string; onlyFound: boolean; coordinates: string }
/** The cities of each country as text; see scripts/build_cities.py. */
export type Places = ReadonlyMap<string, string>

export const parsePlaces = (text: string): Places =>
  new Map(
    text
      .slice(1)
      .trimEnd()
      .split('\n>')
      .map((block) => {
        const end = block.indexOf('\n')
        return [block.slice(0, end), block.slice(end + 1)] as const
      }),
  )

let loading: Promise<Places> | undefined
/** The list comes with the program, so it also opens without internet. */
export const loadPlaces = () =>
  (loading ??= import('./cities.txt?raw').then((file) => parsePlaces(file.default)))

/** In alphabetical order; the districts of Turkey after its provinces, and only for those who search. */
export const citiesOf = (places: Places, country: string, language: Language): City[] => {
  const { compare } = new Intl.Collator(language)
  /** ‘Ewa Beach belongs to E. */
  const sorted = (label: string) => label.replace(/^[^\p{L}\p{N}]+/u, '')
  return (places.get(country)?.split('\n') ?? [])
    .map((line) => {
      const [name = '', region = '', latitude, longitude, names = ''] = line.split('\t')
      // The first other name is the Turkish one if it is marked.
      const turkish = names.startsWith('=') ? names.slice(1).split(',', 1)[0] : undefined
      const label = language === 'tr' && turkish ? turkish : name
      return {
        id: `${name}|${region}`,
        label,
        hint: region,
        names: `${name},${names.replace('=', '')}`,
        coordinates: `${latitude},${longitude}`,
        onlyFound: country === 'TR' && region !== '',
      }
    })
    .sort(
      (one, other) =>
        Number(one.onlyFound) - Number(other.onlyFound) ||
        compare(sorted(one.label), sorted(other.label)) ||
        compare(one.hint, other.hint),
    )
}

const regionNames = (language: Language) =>
  new Intl.DisplayNames([language], { type: 'region', fallback: 'none' })
const regions = { tr: regionNames('tr'), en: regionNames('en') }

export const countryName = (code: string, language: Language) =>
  code ? (regions[language].of(code) ?? '') : ''

export const countriesOf = (places: Places, language: Language): Choice[] =>
  [...places.keys()]
    .map((id) => ({
      id,
      label: countryName(id, language),
      names: `${countryName(id, 'en')},${countryName(id, 'tr')}${id === 'TR' ? ',Turkey' : ''}`,
    }))
    .filter((country) => country.label)
    .sort((one, other) => one.label.localeCompare(other.label, language))

/** The region chosen in Windows. Nothing is asked on the internet. */
export const ownCountry = () => {
  const country =
    window.hooloDesktop?.country || new Intl.Locale(navigator.language).maximize().region || ''
  return /^[A-Z]{2}$/.test(country) ? country : ''
}
