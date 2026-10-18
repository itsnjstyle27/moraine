export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <rect width="32" height="32" rx="8" fill="var(--c-ink)" />
      <path d="M4 23 L12 10 L16 16 L19 12 L28 23 Z" fill="var(--c-page)" />
      <ellipse cx="17" cy="23.2" rx="6.5" ry="2.2" fill="var(--c-accent)" />
    </svg>
  )
}
