import { t } from '../../i18n'
import type { MessageKey } from '../../i18n'
import { Segmented, TextInput } from '../../ui/controls'

export function FolderInput({
  value,
  onChange,
}: {
  value: string
  onChange: (path: string) => void
}) {
  const choose = async () => {
    const path = await window.hooloDesktop?.chooseFolder()
    if (path) onChange(path)
  }
  return (
    <div className="input-with-action">
      <TextInput
        value={value}
        placeholder={t('automations.folder')}
        aria-label={t('automations.folder')}
        onChange={(event) => onChange(event.target.value)}
      />
      <button type="button" onClick={() => void choose()}>
        {t('common.choose')}
      </button>
    </div>
  )
}

export function Options<T extends string>({
  value,
  options,
  label,
  onChange,
}: {
  value: T
  options: Record<T, MessageKey>
  label: string
  onChange: (value: T) => void
}) {
  const choices = (Object.entries(options) as Array<[T, MessageKey]>).map(([option, key]) => ({
    value: option,
    label: t(key),
  }))
  return <Segmented value={value} options={choices} label={label} onChange={onChange} />
}
