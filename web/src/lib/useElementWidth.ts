import { useLayoutEffect, useRef, useState, type RefObject } from 'react'

/** Width of an element, kept current with a ResizeObserver (for SVG charts). */
export function useElementWidth<T extends HTMLElement>(fallback = 360): [RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(fallback)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.getBoundingClientRect().width || fallback)
    const observer = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w) setWidth(w)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [fallback])
  return [ref, width]
}
