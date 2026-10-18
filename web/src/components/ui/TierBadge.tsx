import { cn } from '@/lib/cn'
import { tierMeta, type RiskTier } from '@/lib/risk'

/**
 * Four ascending bars filled up to the tier's level. The glyph carries the tier by shape, so
 * the status colour is never the only cue (the colour is decorative reinforcement).
 */
export function TierGlyph({ tier, className }: { tier: RiskTier; className?: string }) {
  const meta = tierMeta(tier)
  return (
    <svg viewBox="0 0 16 12" aria-hidden className={cn('h-3 w-4 shrink-0', className)}>
      {[0, 1, 2, 3].map((i) => {
        const h = 3 + i * 3
        const filled = i < meta.level
        return (
          <rect
            key={i}
            x={i * 4}
            y={12 - h}
            width={3}
            height={h}
            rx={0.8}
            fill={filled ? `var(${meta.colorVar})` : 'var(--c-line-strong)'}
          />
        )
      })}
    </svg>
  )
}

export function TierBadge({ tier, className, compact = false }: { tier: RiskTier; className?: string; compact?: boolean }) {
  const meta = tierMeta(tier)
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap text-ink',
        className,
      )}
    >
      <TierGlyph tier={tier} />
      {compact ? meta.short : meta.label}
      <span className="sr-only"> risk</span>
    </span>
  )
}
