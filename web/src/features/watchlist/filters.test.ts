import { describe, expect, it } from 'vitest'
import type { LakeSummary } from '@/data/schema.gen'
import { applyFilters, DEFAULT_FILTERS, isFiltered, toCsv } from './filters'

function lake(overrides: Partial<LakeSummary>): LakeSummary {
  return {
    id: 'G000000E00000N',
    name: null,
    lon: 88.2,
    lat: 27.9,
    elevation_m: 5000,
    area_km2: 0.5,
    area_year: 2025,
    first_area_km2: 0.4,
    first_year: 1990,
    change_pct: 25,
    trend_km2_per_decade: 0.03,
    trend_significant: true,
    risk_rank: 1,
    risk_score: 0.5,
    hazard_score: 0.5,
    exposure_score: 0.5,
    tier: 'high',
    glacier_contact: true,
    volume_mcm: 10,
    buildings_exposed: 100,
    nearest_settlement: 'Lachen',
    first_arrival_min: 60,
    ...overrides,
  }
}

const lakes = [
  lake({ id: 'A', name: 'South Lhonak', risk_rank: 2, tier: 'very_high', area_km2: 1.6, change_pct: 80 }),
  lake({ id: 'B', risk_rank: 1, tier: 'high', area_km2: 0.2, change_pct: 5, glacier_contact: false }),
  lake({ id: 'C', risk_rank: 3, tier: 'low', area_km2: 0.9, change_pct: null, trend_significant: false }),
]

describe('watchlist filters', () => {
  it('sorts by risk rank by default', () => {
    expect(applyFilters(lakes, DEFAULT_FILTERS).map((l) => l.id)).toEqual(['B', 'A', 'C'])
  })

  it('sorts by growth with new lakes last', () => {
    expect(applyFilters(lakes, { ...DEFAULT_FILTERS, sort: 'growth' }).map((l) => l.id)).toEqual(['A', 'B', 'C'])
  })

  it('filters by tier, search text, growth and glacier contact', () => {
    expect(applyFilters(lakes, { ...DEFAULT_FILTERS, tiers: ['very_high', 'low'] }).map((l) => l.id)).toEqual(['A', 'C'])
    expect(applyFilters(lakes, { ...DEFAULT_FILTERS, query: 'lhonak' }).map((l) => l.id)).toEqual(['A'])
    expect(applyFilters(lakes, { ...DEFAULT_FILTERS, growingOnly: true }).map((l) => l.id)).toEqual(['B', 'A'])
    expect(applyFilters(lakes, { ...DEFAULT_FILTERS, glacierContactOnly: true }).map((l) => l.id)).toEqual(['A', 'C'])
  })

  it('knows when filters are active', () => {
    expect(isFiltered(DEFAULT_FILTERS)).toBe(false)
    expect(isFiltered({ ...DEFAULT_FILTERS, query: 'x' })).toBe(true)
  })

  it('exports CSV with escaping', () => {
    const csv = toCsv([lake({ id: 'A', name: 'Lake "one", upper' })])
    const [header, row] = csv.split('\n')
    expect(header?.startsWith('risk_rank,id,name,tier')).toBe(true)
    expect(row).toContain('"Lake ""one"", upper"')
  })
})
