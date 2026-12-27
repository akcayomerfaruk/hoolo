import { t } from '../../i18n'
import { Combobox } from '../../ui/Combobox'
import { computerStore, loadApps } from './store'

/** The name of a program, with the installed ones as suggestions. */
export function AppInput({
  value,
  onChange,
  onPick,
}: {
  value: string
  onChange: (name: string) => void
  onPick?: (name: string) => void
}) {
  const apps = computerStore.use((state) => state.apps)
  return (
    <Combobox
      value={value}
      options={apps}
      label={t('automations.app_name')}
      placeholder={t('automations.app_hint')}
      onFocus={() => void loadApps().catch(() => undefined)}
      onChange={onChange}
      onPick={onPick}
    />
  )
}
