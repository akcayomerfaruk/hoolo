import type { ReactNode } from 'react'

import { useArrival } from './useArrival'
import { useGesture } from './useGesture'

export type FigureKind = DesktopPreferences['petKind']
export type Mood = 'idle' | 'listening' | 'thinking' | 'speaking' | 'asking' | 'happy' | 'sad'

const eyes = (left: number, right: number, height: number, size = 4.5) => (
  <g className="figure-eyes">
    <circle cx={left} cy={height} r={size} />
    <circle cx={right} cy={height} r={size} />
  </g>
)

/** Drawn here in the colours of the theme, so they are sharp in every size. */
const FIGURES: Record<Exclude<FigureKind, 'custom'>, ReactNode> = {
  logo: (
    <>
      <circle className="figure-body" cx="50" cy="50" r="38" />
      <circle className="figure-line" cx="50" cy="50" r="27" />
      <path className="figure-letter" d="M40 38v24M60 38v24M40 50h20" />
    </>
  ),
  cat: (
    <>
      <path className="figure-dark figure-ears" d="M20 46 23 13l22 15zM80 46 77 13 55 28z" />
      <circle className="figure-body" cx="50" cy="54" r="33" />
      {eyes(37, 63, 51)}
      <path className="figure-nose" d="M46 61h8l-4 5z" />
      <path
        className="figure-lines"
        d="M50 66q-5 7-10 3M50 66q5 7 10 3M11 57l15 3M11 67l15-2M89 57l-15 3M89 67l-15-2"
      />
    </>
  ),
  owl: (
    <>
      <path className="figure-dark figure-ears" d="M22 34 24 12l20 13zM78 34 76 12 56 25z" />
      <ellipse className="figure-body" cx="50" cy="55" rx="33" ry="36" />
      <ellipse className="figure-light" cx="50" cy="75" rx="19" ry="14" />
      <circle className="figure-light" cx="37" cy="46" r="13" />
      <circle className="figure-light" cx="63" cy="46" r="13" />
      {eyes(37, 63, 46, 6)}
      <path className="figure-beak" d="M45 56h10l-5 9z" />
    </>
  ),
  robot: (
    <>
      <g className="figure-feeler">
        <path className="figure-antenna" d="M50 26V14" />
        <circle className="figure-beak" cx="50" cy="12" r="5" />
      </g>
      <rect className="figure-body" x="17" y="25" width="66" height="56" rx="17" />
      <rect className="figure-light" x="26" y="37" width="48" height="28" rx="13" />
      {eyes(38, 62, 51)}
      <path className="figure-mouth" d="M43 73h14" />
    </>
  ),
}

function Drawing({ kind, picture }: { kind: FigureKind; picture?: string | null }) {
  return kind === 'custom' && picture ? (
    <img src={picture} alt="" draggable={false} />
  ) : (
    <svg viewBox="0 0 100 100">{FIGURES[kind === 'custom' ? 'logo' : kind]}</svg>
  )
}

/** Without a mood it is only a picture; with one it is alive and greets when it is chosen. */
export function Figure({
  kind,
  picture,
  mood,
}: {
  kind: FigureKind
  picture?: string | null
  mood?: Mood
}) {
  const gesture = useGesture(mood)
  const leaving = useArrival({ kind, picture }, mood !== undefined)
  return (
    <span
      className={`figure figure-${mood ?? 'still'} ${leaving ? `figure-arriving figure-is-${kind}` : gesture ? `figure-${gesture}` : ''}`}
      aria-hidden="true"
    >
      <Drawing key={`${kind} ${picture ?? ''}`} kind={kind} picture={picture} />
      {leaving && (
        <span className="figure-leaving" key="leaving">
          <Drawing {...leaving} />
        </span>
      )}
    </span>
  )
}
