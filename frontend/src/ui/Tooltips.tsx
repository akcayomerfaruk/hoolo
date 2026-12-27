import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const DELAY_MS = 450

type Tip = { text: string; x: number; y: number; below: boolean }

/** One tooltip for the whole window: it shows the name of the icon button under the mouse. */
export function Tooltips() {
  const [tip, setTip] = useState<Tip | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => {
    const hide = () => {
      clearTimeout(timer.current)
      setTip(null)
    }
    const show = (event: Event) => {
      const target = event.target instanceof Element ? event.target.closest('[data-tip]') : null
      hide()
      if (!target || (event.type === 'focusin' && !target.matches(':focus-visible'))) return
      timer.current = setTimeout(() => {
        const text = target.getAttribute('data-tip')
        if (!text || !target.isConnected || target.getAttribute('aria-expanded') === 'true') return
        // The sections of the settings only lose their names in a narrow window.
        if (target.textContent === text && getComputedStyle(target).fontSize !== '0px') return
        const { left, width, top, bottom } = target.getBoundingClientRect()
        const below = top < 60
        setTip({
          text,
          x: Math.max(60, Math.min(window.innerWidth - 60, left + width / 2)),
          y: below ? bottom + 8 : top - 8,
          below,
        })
      }, DELAY_MS)
    }
    const shows = ['pointerover', 'focusin']
    const hides = ['pointerdown', 'keydown', 'wheel', 'focusout']
    shows.forEach((name) => document.addEventListener(name, show))
    hides.forEach((name) => document.addEventListener(name, hide, { capture: true, passive: true }))
    return () => {
      hide()
      shows.forEach((name) => document.removeEventListener(name, show))
      hides.forEach((name) => document.removeEventListener(name, hide, { capture: true }))
    }
  }, [])

  // Screen readers already know the name of the button.
  return (
    tip &&
    createPortal(
      <span
        className={`tooltip ${tip.below ? 'is-below' : ''}`}
        style={{ left: tip.x, top: tip.y }}
        aria-hidden="true"
        popover="manual"
        ref={(element) => element?.showPopover()}
      >
        {tip.text}
      </span>,
      document.body,
    )
  )
}
