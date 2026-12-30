import { t } from '../../i18n'
import { Button, IconButton } from '../../ui/controls'
import { Icon } from '../../ui/Icon'
import { MenuItems, Popover } from '../../ui/Popover'
import { newStep, STEPS, withKey } from './catalog'
import type { KeyedStep } from './catalog'
import { StepForm } from './StepForm'

const MAX_STEPS = 12

/** What an automation does, in order. */
export function StepList({
  items,
  onChange,
}: {
  items: KeyedStep[]
  onChange: (change: (items: KeyedStep[]) => KeyedStep[]) => void
}) {
  const move = (index: number, by: number) =>
    onChange((current) => {
      const next = [...current]
      const [item] = next.splice(index, 1)
      next.splice(index + by, 0, item)
      return next
    })

  return (
    <>
      <ol className="step-list">
        {items.map(({ key, step }, index) => {
          const about = STEPS.find((item) => item.kind === step.kind)!
          return (
            <li key={key}>
              <span className="icon-tile">
                <Icon name={about.icon} />
              </span>
              <strong>{t(about.label)}</strong>
              <span className="step-actions">
                <IconButton
                  icon="up"
                  label={t('automations.move_up')}
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                />
                <IconButton
                  icon="down"
                  label={t('automations.move_down')}
                  disabled={index === items.length - 1}
                  onClick={() => move(index, 1)}
                />
                <IconButton
                  icon="trash"
                  label={t('automations.remove_step')}
                  onClick={() => onChange((current) => current.filter((item) => item.key !== key))}
                />
              </span>
              <div className="step-form">
                <StepForm
                  step={step}
                  onChange={(value) =>
                    onChange((current) =>
                      current.map((item) => (item.key === key ? { key, step: value } : item)),
                    )
                  }
                />
              </div>
            </li>
          )
        })}
      </ol>
      {items.length < MAX_STEPS && (
        <Popover
          label={t('automations.add_step')}
          role="menu"
          className="step-menu"
          trigger={(props) => (
            <Button className="add-step" icon="plus" aria-haspopup="menu" {...props}>
              {t('automations.add_step')}
            </Button>
          )}
        >
          {(close) => (
            <MenuItems
              close={close}
              items={STEPS.map((option) => ({
                label: t(option.label),
                icon: option.icon,
                run: () => onChange((current) => [...current, withKey(newStep(option.kind))]),
              }))}
            />
          )}
        </Popover>
      )}
    </>
  )
}
