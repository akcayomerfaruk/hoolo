import { useState } from 'react'

import { navigate } from '../../core/route'
import { t } from '../../i18n'
import { Button, Field, Segmented, TextInput } from '../../ui/controls'
import { Dialog } from '../../ui/Dialog'
import { createNote } from '../notes/store'
import { settingsStore } from '../settings/store'
import { forgetResult, recordingStore, startRecording } from './recording'

export function NewRecording({ onClose }: { onClose: () => void }) {
  const [title, setTitle] = useState('')
  const [source, setSource] = useState<'room' | 'computer'>('room')
  const [allowed, setAllowed] = useState(false)
  const starting = recordingStore.use((state) => state.phase === 'starting')
  const offline = settingsStore.use(
    (state) => state.providers?.groups.stt.find((option) => option.selected)?.id === 'vosk',
  )

  return (
    <Dialog
      title={t('recording.new')}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            icon="mic"
            busy={starting}
            disabled={!allowed}
            onClick={() =>
              void startRecording(title.trim(), source === 'computer').then(
                (started) => started && onClose(),
              )
            }
          >
            {t('recording.start')}
          </Button>
        </>
      }
    >
      <p className="dialog-text">{t(offline ? 'recording.text_offline' : 'recording.text')}</p>
      <Field label={t('recording.title')}>
        {(id) => (
          <TextInput
            id={id}
            value={title}
            maxLength={200}
            placeholder={t('recording.title_example')}
            onChange={(event) => setTitle(event.target.value)}
            data-autofocus
          />
        )}
      </Field>
      <Field
        label={t('recording.source')}
        hint={t(source === 'room' ? 'recording.room_text' : 'recording.computer_text')}
      >
        {() => (
          <Segmented
            value={source}
            label={t('recording.source')}
            onChange={setSource}
            options={[
              { value: 'room', label: t('recording.room') },
              { value: 'computer', label: t('recording.computer') },
            ]}
          />
        )}
      </Field>
      <label className="check-line">
        <input
          type="checkbox"
          checked={allowed}
          onChange={(event) => setAllowed(event.target.checked)}
        />
        <span>{t('recording.allowed')}</span>
      </label>
    </Dialog>
  )
}

/** Shown wherever the user is when the note is ready. */
export function RecordingResult() {
  const result = recordingStore.use((state) => state.result)
  return result && <Result key={result.recording.id} {...result} />
}

function Result({
  recording,
  tasks,
}: NonNullable<ReturnType<typeof recordingStore.get>['result']>) {
  const [chosen, setChosen] = useState(() => new Set(tasks.map((_, index) => index)))
  const [saving, setSaving] = useState(false)
  const toggle = (index: number) =>
    setChosen((current) => {
      const next = new Set(current)
      if (!next.delete(index)) next.add(index)
      return next
    })
  const finish = async (open: boolean) => {
    setSaving(true)
    for (const [index, title] of tasks.entries())
      if (chosen.has(index)) await createNote({ kind: 'todo', title })
    forgetResult()
    if (open) navigate(`notes/${recording.note_id}`)
  }

  return (
    <Dialog
      title={t('recording.ready')}
      size="small"
      onClose={forgetResult}
      footer={
        <>
          {tasks.length > 0 && <Button onClick={forgetResult}>{t('recording.skip')}</Button>}
          <Button variant="primary" busy={saving} onClick={() => void finish(true)}>
            {t(chosen.size > 0 ? 'recording.add_and_open' : 'recording.open')}
          </Button>
        </>
      }
    >
      <p className="dialog-text">
        <strong>{recording.title}</strong>
      </p>
      {recording.problem && <p className="dialog-text">{recording.problem}</p>}
      {tasks.length > 0 && (
        <>
          <p className="dialog-text">{t('recording.tasks')}</p>
          {tasks.map((task, index) => (
            <label className="check-line" key={task}>
              <input type="checkbox" checked={chosen.has(index)} onChange={() => toggle(index)} />
              <span>{task}</span>
            </label>
          ))}
        </>
      )}
    </Dialog>
  )
}
