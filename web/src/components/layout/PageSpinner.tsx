export function PageSpinner({ label = 'Loading' }: { label?: string }) {
  return (
    <output className="flex h-full min-h-48 items-center justify-center gap-3 text-sm text-ink-2">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-line-strong border-t-accent" aria-hidden />
      {label}…
    </output>
  )
}
