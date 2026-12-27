import { useEffect, useState } from 'react'

import { client } from '../../core/client'
import { navigate } from '../../core/route'
import {
  currentLanguage,
  daysFromToday,
  formatDate,
  formatMoment,
  formatPercent,
  formatDay,
  t,
} from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { Card, Loading } from '../../ui/layout'
import { activityStore } from '../activity/store'
import { greeting } from '../chat/greeting'
import { sendMessage } from '../chat/store'
import { MyFigure } from '../companion/MyFigure'
import { FocusCard } from '../focus/FocusCard'
import { noteStore, updateNote } from '../notes/store'
import { settingsStore } from '../settings/store'
import { dueWords } from '../words/review'
import { wordStore } from '../words/store'
import { Player } from './Player'
import { skyIcon } from './sky'
import { homeStore, loadEvents, loadWeather } from './store'

const SHOWN = 5

function Ask() {
  const [text, setText] = useState('')
  const send = async () => {
    if (await sendMessage(text)) navigate('chat')
  }
  return (
    <form
      className="home-ask"
      onSubmit={(event) => {
        event.preventDefault()
        void send()
      }}
    >
      <input
        value={text}
        placeholder={t('quick.ask')}
        aria-label={t('quick.ask')}
        autoComplete="off"
        onChange={(event) => setText(event.target.value)}
      />
      <IconButton icon="wave" label={t('pet.talk')} onClick={() => navigate('live')} />
      <IconButton
        icon="send"
        type="submit"
        className="home-send"
        label={t('quick.send')}
        disabled={!text.trim()}
      />
    </form>
  )
}

function WeatherCard() {
  const { place, weather, weatherError } = homeStore.use((state) => state)
  const hour = new Date().getHours()
  if (place === '') {
    return (
      <Card title={t('home.weather')} icon="cloud" description={t('home.no_city')}>
        <Button onClick={() => navigate('settings/general')}>{t('home.choose_city')}</Button>
      </Card>
    )
  }
  return (
    <Card
      title={place ?? t('home.weather')}
      className="weather"
      actions={
        weatherError ? (
          <Button variant="quiet" icon="refresh" onClick={() => void loadWeather(true)}>
            {t('common.retry')}
          </Button>
        ) : undefined
      }
    >
      {weather ? (
        <>
          <div className="weather-now">
            <Icon name={skyIcon(weather.code, hour < 6 || hour >= 20)} size={46} />
            <strong>{weather.temperature}°</strong>
            <span>
              {weather.sky}
              <small>{t('home.feels_like', { degrees: weather.feels_like ?? '?' })}</small>
            </span>
          </div>
          <ul>
            {weather.days.map((day) => (
              <li key={day.date}>
                <span>
                  {daysFromToday(`${day.date}T12:00:00`) === 0
                    ? t('date.today')
                    : formatDate(`${day.date}T12:00:00`, { weekday: 'long' })}
                </span>
                <Icon name={skyIcon(day.code)} />
                <span className="weather-rain">{day.rain >= 20 && formatPercent(day.rain)}</span>
                <span>
                  <b>{day.high}°</b> {day.low}°
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : weatherError ? (
        <p className="hint">{weatherError}</p>
      ) : (
        <Loading label={t('common.loading')} />
      )}
    </Card>
  )
}

function TodoCard() {
  const { notes, loaded } = noteStore.use((state) => state)
  const waiting = notes
    .filter(
      (note) =>
        note.kind === 'todo' &&
        !note.done &&
        (!note.due_on || daysFromToday(`${note.due_on}T12:00:00`) <= 0),
    )
    .sort((a, b) => (a.due_on ?? '9').localeCompare(b.due_on ?? '9'))
  return (
    <Card
      title={t('home.todos')}
      icon="check"
      actions={
        <Button variant="quiet" onClick={() => navigate('notes')}>
          {t(waiting.length > SHOWN ? 'home.all' : 'common.add')}
        </Button>
      }
    >
      {loaded && waiting.length === 0 ? (
        <p className="hint">{t('home.no_todos')}</p>
      ) : (
        <ul className="home-list">
          {waiting.slice(0, SHOWN).map((note) => (
            <li key={note.id}>
              <label>
                <input
                  type="checkbox"
                  checked={false}
                  onChange={() => void updateNote(note.id, { done: true })}
                />
                <span>{note.title}</span>
              </label>
              {note.due_on && daysFromToday(`${note.due_on}T12:00:00`) < 0 && (
                <small className="is-late">{formatDay(`${note.due_on}T12:00:00`)}</small>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function ComingCard() {
  const jobs = activityStore.use((state) => state.jobs)
  const { events, eventsError } = homeStore.use((state) => state)
  const connected = settingsStore.use(
    (state) => state.providers?.credentials.google_workspace.calendar_connected ?? false,
  )
  const coming = [
    ...jobs.map((job) => ({
      key: job.id,
      title: job.title,
      at: job.run_at_utc,
      allDay: false,
      icon: job.kind === 'alarm' ? ('clock' as const) : ('bell' as const),
    })),
    ...(events ?? []).map((event, index) => ({
      key: `event-${index}`,
      title: event.title,
      at: event.all_day ? `${event.start}T00:00:00` : event.start,
      allDay: event.all_day,
      icon: 'calendar' as const,
    })),
  ]
    .sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime())
    .slice(0, SHOWN)
  return (
    <Card
      title={t('home.coming')}
      icon="calendar"
      actions={
        <Button variant="quiet" onClick={() => navigate('activity')}>
          {t('home.all')}
        </Button>
      }
    >
      {coming.length === 0 ? (
        <p className="hint">{t('home.nothing_coming')}</p>
      ) : (
        <ul className="home-list">
          {coming.map((item) => (
            <li key={item.key}>
              <Icon name={item.icon} size={17} />
              <span>{item.title}</span>
              <small>{item.allDay ? formatDay(item.at) : formatMoment(item.at)}</small>
            </li>
          ))}
        </ul>
      )}
      {eventsError ? (
        <p className="hint">{eventsError}</p>
      ) : (
        !connected && (
          <button type="button" className="home-link" onClick={() => navigate('settings/accounts')}>
            {t('home.connect_calendar')}
          </button>
        )
      )}
    </Card>
  )
}

function WordsCard() {
  const words = wordStore.use((state) => state.words)
  const due = dueWords(words).length
  if (!due) return null
  return (
    <Card
      title={t('review.waiting', { count: due })}
      icon="book"
      description={t('review.waiting_text')}
      actions={
        <Button variant="primary" onClick={() => navigate('words/review')}>
          {t('review.start')}
        </Button>
      }
    />
  )
}

/** The day at a glance. */
export function HomePage() {
  const location = settingsStore.use(
    (state) => `${state.general?.default_location} ${state.general?.default_coordinates}`,
  )
  const connected = settingsStore.use(
    (state) => state.providers?.credentials.google_workspace.calendar_connected,
  )
  useEffect(() => client.whenOnline(() => void loadWeather()), [location])
  useEffect(() => client.whenOnline(() => void loadEvents()), [connected])

  return (
    <section className="page home" aria-label={t('nav.home')}>
      <header className="home-header">
        <MyFigure mood="happy" />
        <div>
          <h1>{t(greeting())}</h1>
          <p>
            {new Intl.DateTimeFormat(currentLanguage() === 'tr' ? 'tr-TR' : 'en-GB', {
              weekday: 'long',
              day: 'numeric',
              month: 'long',
            }).format(new Date())}
          </p>
        </div>
      </header>
      <div className="page-body">
        <Ask />
        <Player />
        <WordsCard />
        <div className="home-grid">
          <WeatherCard />
          <TodoCard />
          <ComingCard />
          <FocusCard />
        </div>
      </div>
    </section>
  )
}
