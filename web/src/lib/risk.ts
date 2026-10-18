import type { LakeSummary } from '@/data/schema.gen'

export type RiskTier = LakeSummary['tier']

export interface TierMeta {
  tier: RiskTier
  label: string
  short: string
  /** CSS variable of the fixed status colour (never used for text). */
  colorVar: string
  /** Number of filled bars in the tier glyph, so the tier never relies on colour alone. */
  level: 0 | 1 | 2 | 3 | 4
  description: string
}

export const TIERS: readonly TierMeta[] = [
  {
    tier: 'very_high',
    label: 'Very high',
    short: 'V. high',
    colorVar: '--c-critical',
    level: 4,
    description: 'Large or fast-growing lake with a strong trigger and many people or assets downstream.',
  },
  {
    tier: 'high',
    label: 'High',
    short: 'High',
    colorVar: '--c-serious',
    level: 3,
    description: 'Several hazard factors are elevated and the flood path reaches exposed assets.',
  },
  {
    tier: 'moderate',
    label: 'Moderate',
    short: 'Mod.',
    colorVar: '--c-warning',
    level: 2,
    description: 'Some hazard factors are elevated, or the flood path reaches few assets.',
  },
  {
    tier: 'low',
    label: 'Low',
    short: 'Low',
    colorVar: '--c-good',
    level: 1,
    description: 'Small, stable lake, or one whose flood would not reach exposed assets.',
  },
  {
    tier: 'insufficient_data',
    label: 'Insufficient data',
    short: 'No data',
    colorVar: '--c-unknown',
    level: 0,
    description: 'Not observed often enough to judge growth.',
  },
] as const

const BY_TIER = new Map(TIERS.map((t) => [t.tier, t]))

export function tierMeta(tier: RiskTier): TierMeta {
  const meta = BY_TIER.get(tier)
  if (!meta) throw new Error(`unknown tier ${tier}`)
  return meta
}

export function tierColor(tier: RiskTier): string {
  return `var(${tierMeta(tier).colorVar})`
}

/** Resolved hex colours for MapLibre, which cannot read CSS variables. */
export const TIER_HEX: Record<RiskTier, string> = {
  very_high: '#d03b3b',
  high: '#ec835a',
  moderate: '#fab219',
  low: '#0ca30c',
  insufficient_data: '#8b98a8',
}

export const TIER_ORDER: Record<RiskTier, number> = {
  very_high: 0,
  high: 1,
  moderate: 2,
  low: 3,
  insufficient_data: 4,
}
