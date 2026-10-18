import type { LakeSummary } from '@/data/schema.gen'
import { TIER_ORDER, type RiskTier } from '@/lib/risk'

export type SortKey = 'risk' | 'growth' | 'area' | 'elevation'

export interface WatchlistFilters {
  query: string
  tiers: RiskTier[]
  sort: SortKey
  growingOnly: boolean
  glacierContactOnly: boolean
}

export const DEFAULT_FILTERS: WatchlistFilters = {
  query: '',
  tiers: [],
  sort: 'risk',
  growingOnly: false,
  glacierContactOnly: false,
}

export const SORT_LABELS: Record<SortKey, string> = {
  risk: 'Risk rank',
  growth: 'Growth since first year',
  area: 'Area',
  elevation: 'Elevation',
}

function matchesQuery(lake: LakeSummary, query: string): boolean {
  if (!query) return true
  const q = query.trim().toLowerCase()
  return (
    lake.id.toLowerCase().includes(q) ||
    (lake.name?.toLowerCase().includes(q) ?? false) ||
    (lake.nearest_settlement?.toLowerCase().includes(q) ?? false)
  )
}

export function applyFilters(lakes: LakeSummary[], f: WatchlistFilters): LakeSummary[] {
  const out = lakes.filter(
    (lake) =>
      matchesQuery(lake, f.query) &&
      (f.tiers.length === 0 || f.tiers.includes(lake.tier)) &&
      (!f.growingOnly || (lake.trend_significant && (lake.trend_km2_per_decade ?? 0) > 0)) &&
      (!f.glacierContactOnly || lake.glacier_contact),
  )
  const by: Record<SortKey, (a: LakeSummary, b: LakeSummary) => number> = {
    risk: (a, b) => a.risk_rank - b.risk_rank,
    growth: (a, b) => (b.change_pct ?? -Infinity) - (a.change_pct ?? -Infinity),
    area: (a, b) => b.area_km2 - a.area_km2,
    elevation: (a, b) => b.elevation_m - a.elevation_m,
  }
  return out.sort((a, b) => by[f.sort](a, b) || TIER_ORDER[a.tier] - TIER_ORDER[b.tier] || a.id.localeCompare(b.id))
}

export function isFiltered(f: WatchlistFilters): boolean {
  return Boolean(f.query) || f.tiers.length > 0 || f.growingOnly || f.glacierContactOnly
}

/** CSV export of the current watchlist view. */
export function toCsv(lakes: LakeSummary[]): string {
  const columns: (keyof LakeSummary)[] = [
    'risk_rank',
    'id',
    'name',
    'tier',
    'risk_score',
    'hazard_score',
    'exposure_score',
    'lat',
    'lon',
    'elevation_m',
    'area_km2',
    'area_year',
    'first_area_km2',
    'first_year',
    'change_pct',
    'trend_km2_per_decade',
    'trend_significant',
    'glacier_contact',
    'volume_mcm',
    'buildings_exposed',
    'nearest_settlement',
    'first_arrival_min',
  ]
  const escape = (value: unknown) => {
    if (value == null) return ''
    const text = String(value)
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  return [columns.join(','), ...lakes.map((lake) => columns.map((c) => escape(lake[c])).join(','))].join('\n')
}

export function download(filename: string, content: string, type: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
