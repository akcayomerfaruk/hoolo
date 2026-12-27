import type { LiveState } from '../../core/types'

export function LiveOrb({
  state,
  size,
  label,
  onClick,
  disabled,
}: {
  state: LiveState
  size: 'inline' | 'focus'
  label: string
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      className={`orb orb-${size} orb-${state.toLowerCase()}`}
      aria-label={label}
      data-tip={size === 'inline' ? label : undefined}
      onClick={onClick}
      disabled={disabled}
    >
      <span className="orb-halo" />
      <span className="orb-halo orb-halo-late" />
      <span className="orb-core" />
    </button>
  )
}
