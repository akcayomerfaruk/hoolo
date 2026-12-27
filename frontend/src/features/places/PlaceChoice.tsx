import { useEffect, useMemo, useState } from 'react'

import { languageStore, t } from '../../i18n'
import { Field } from '../../ui/controls'
import { Row } from '../../ui/layout'
import { SearchSelect } from '../../ui/SearchSelect'
import { settingsStore, updateGeneral } from '../settings/store'
import { citiesOf, countriesOf, countryName, loadPlaces, ownCountry } from './places'
import type { City, Places } from './places'

/** Country first, then its cities. The place is saved with its position, so the weather is never that of a namesake. */
function usePlaceChoice() {
  const general = settingsStore.use((state) => state.general)
  const language = languageStore.use((state) => state.language)
  const [places, setPlaces] = useState<Places | null>(null)
  useEffect(() => {
    void loadPlaces().then(setPlaces)
  }, [])

  const country = general?.default_country || ownCountry()
  const countries = useMemo(() => (places ? countriesOf(places, language) : []), [places, language])
  const cities = useMemo(
    () => (places ? citiesOf(places, country, language) : []),
    [places, country, language],
  )

  const countrySelect = (id?: string) => (
    <SearchSelect
      id={id}
      label={t('general.country')}
      value={countryName(country, language)}
      chosen={country}
      choices={countries}
      placeholder={t('general.country_choose')}
      searchLabel={t('general.country_search')}
      nothing={t('general.country_nothing')}
      onChange={({ id: chosen }) => {
        if (chosen !== country)
          void updateGeneral({
            default_country: chosen,
            default_location: '',
            default_coordinates: '',
          })
      }}
    />
  )
  const citySelect = (id?: string) => (
    <SearchSelect
      id={id}
      label={t('general.location')}
      value={general?.default_location ?? ''}
      chosen={cities.find((city) => city.coordinates === general?.default_coordinates)?.id}
      choices={cities}
      disabled={!country}
      placeholder={t('general.location_choose')}
      searchLabel={t(
        country === 'TR' ? 'general.location_search_districts' : 'general.location_search',
      )}
      nothing={t('general.location_nothing')}
      onChange={(city) =>
        void updateGeneral({
          default_country: country,
          default_location: city.label,
          default_coordinates: (city as City).coordinates,
        })
      }
    />
  )
  return { countrySelect, citySelect }
}

/** Side by side, for the first setup. */
export function PlaceFields() {
  const { countrySelect, citySelect } = usePlaceChoice()
  return (
    <div className="place-fields">
      <Field label={t('general.country')}>{countrySelect}</Field>
      <Field label={t('general.location')} hint={t('general.location_text')}>
        {citySelect}
      </Field>
    </div>
  )
}

export function PlaceRows() {
  const { countrySelect, citySelect } = usePlaceChoice()
  return (
    <>
      <Row title={t('general.country')}>{countrySelect()}</Row>
      <Row title={t('general.location')} description={t('general.location_text')}>
        {citySelect()}
      </Row>
    </>
  )
}
