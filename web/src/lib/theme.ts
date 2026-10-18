import { useCallback, useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'moraine-theme'

function current(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
}

function apply(theme: Theme): void {
  document.documentElement.dataset.theme = theme
  window.dispatchEvent(new CustomEvent<Theme>('moraine:theme', { detail: theme }))
}

/** The active theme and a toggle. The choice persists per browser (if storage is available). */
export function useTheme(): { theme: Theme; toggle: () => void } {
  const [theme, setTheme] = useState<Theme>(current)

  useEffect(() => {
    const onChange = (event: Event) => setTheme((event as CustomEvent<Theme>).detail)
    window.addEventListener('moraine:theme', onChange)
    // Follow the OS setting until the user picks a theme explicitly.
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onMedia = (event: MediaQueryListEvent) => {
      let stored: string | null = null
      try {
        stored = localStorage.getItem(KEY)
      } catch {
        stored = null
      }
      if (!stored) apply(event.matches ? 'dark' : 'light')
    }
    media.addEventListener('change', onMedia)
    return () => {
      window.removeEventListener('moraine:theme', onChange)
      media.removeEventListener('change', onMedia)
    }
  }, [])

  const toggle = useCallback(() => {
    const next: Theme = current() === 'dark' ? 'light' : 'dark'
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // Storage can be unavailable (private mode); the theme still applies for this visit.
    }
    apply(next)
  }, [])

  return { theme, toggle }
}
