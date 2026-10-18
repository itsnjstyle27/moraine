import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { SeriesPoint, Trend } from '@/data/schema.gen'
import { AreaChart } from './AreaChart'

const series: SeriesPoint[] = Array.from({ length: 12 }, (_, i) => ({
  year: 2010 + i,
  area_km2: i === 5 ? null : 1 + 0.05 * i,
  area_err_km2: 0.03,
  observed_share: i === 5 ? 0.2 : 1,
  looks: 3,
  sensors: i >= 6 ? ['landsat', 'sentinel2'] : ['landsat'],
  quality: i === 5 ? 'missing' : 'good',
}))

const trend: Trend = {
  slope_km2_per_year: 0.05,
  slope_ci: [0.04, 0.06],
  p_value: 0.0004,
  significant: true,
  change_point_year: null,
  rate_before: null,
  rate_after: null,
  drainage_years: [],
}

describe('AreaChart', () => {
  it('describes the series for screen readers', () => {
    render(<AreaChart series={series} trend={trend} width={400} />)
    const chart = screen.getByRole('img')
    expect(chart).toHaveAccessibleName(/1\.00 km² in 2010 → 1\.55 km² in 2021/)
    expect(chart).toHaveAccessibleName(/\+0\.500 km² per decade \(p < 0\.001\)/)
  })

  it('offers a table view with every year, newest first', () => {
    render(<AreaChart series={series} trend={trend} width={400} />)
    fireEvent.click(screen.getByRole('radio', { name: 'Table' }))
    const rows = screen.getAllByRole('row')
    expect(rows).toHaveLength(series.length + 1)
    expect(rows[1]).toHaveTextContent('2021')
    expect(rows[7]).toHaveTextContent('missing')
  })
})
