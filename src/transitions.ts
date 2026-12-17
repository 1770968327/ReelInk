import { useLayoutEffect, useRef } from 'react'
import { animate } from 'motion/mini'

const ease = [0.18, 0.76, 0.2, 1] as const

function motionAllowed() {
  return (
    typeof Element.prototype.animate === 'function' &&
    !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  )
}

// Measure only on a selection change. The marker is out of flow, so even a
// fast sequence of switches never changes the dimensions of a list or panel.
export function useIndicator(selection: string) {
  const ref = useRef<HTMLSpanElement>(null)
  const previous = useRef<HTMLElement | null>(null)
  useLayoutEffect(() => {
    const mark = ref.current
    const button = mark?.parentElement
    const from = previous.current
    previous.current = button ?? null
    if (!button || !mark || !from?.isConnected || from === button || !motionAllowed()) return
    const a = from.getBoundingClientRect()
    const b = button.getBoundingClientRect()
    if (!a.width || !b.width) return
    const x = a.left + a.width / 2 - b.left - b.width / 2
    const y = a.top + a.height / 2 - b.top - b.height / 2
    const dx = Math.round(x * 100) / 100
    const dy = Math.round(y * 100) / 100
    const active = animate(
      mark,
      {
        transform: [
          'translate(' + dx + 'px,' + dy + 'px) scaleX(' + a.width / b.width + ')',
          'translate(0px,0px) scaleX(1)',
        ],
        opacity: [0.62, 1],
      },
      { duration: 0.21, ease: [...ease] },
    )
    return () => active.cancel()
  }, [selection])
  return ref
}

export function useReveal(key: string, duration = 0.17) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (!ref.current || !motionAllowed()) return
    const active = animate(ref.current, { opacity: [0.28, 1] }, { duration, ease: [...ease] })
    return () => active.cancel()
  }, [key, duration])
  return ref
}
