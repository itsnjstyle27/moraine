import { scaleLinear } from 'd3-scale'
import { area as d3area, line as d3line } from 'd3-shape'
import { useId, useMemo, useRef, useState, type PointerEvent } from 'react'
import type { SeriesPoint, Trend } from '@/data/schema.gen'
import { fmtArea, fmtNumber, fmtPercent } from '@/lib/format'
import { Segmented } from '@/components/ui/primitives'

const HEIGHT = 220
const M = { top: 14, right: 14, bottom: 26, left: 44 }

interface Props {
  series: SeriesPoint[]
  trend: Trend | null
  /** Highlighted year (e.g. the time-lapse frame on screen). */
  activeYear?: number
  width: number
}

type Defined = SeriesPoint & { area_km2: number }

function niceMax(value: number): number {
  if (value <= 0) return 0.01
  const exp = 10 ** Math.floor(Math.log10(value))
  const steps = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]
  return (steps.find((s) => s * exp >= value) ?? 10) * exp
}

/** Lake area by year: points for each observation, a band for the area uncertainty, the
 * Theil-Sen trend, and change points. Partial observations are hollow, missing years are gaps. */
export function AreaChart({ series, trend, activeYear, width }: Props) {
  const [view, setView] = useState<'chart' | 'table'>('chart')
  const [hover, setHover] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const clipId = useId()

  const years = series.map((p) => p.year)
  const first = Math.min(...years)
  const last = Math.max(...years)
  const defined = series.filter((p): p is Defined => p.area_km2 != null)
  const maxArea = niceMax(Math.max(0, ...defined.map((p) => p.area_km2 + (p.area_err_km2 ?? 0))) * 1.05)

  const x = useMemo(
    () =>
      scaleLinear()
        .domain([first - 0.5, last + 0.5])
        .range([M.left, width - M.right]),
    [first, last, width],
  )
  const y = useMemo(
    () =>
      scaleLinear()
        .domain([0, maxArea])
        .range([HEIGHT - M.bottom, M.top])
        .nice(4),
    [maxArea],
  )

  // Line and band through good observations only; a missing year breaks them.
  const good = (p: SeriesPoint): p is Defined => p.area_km2 != null && p.quality !== 'missing'
  const linePath = d3line<SeriesPoint>()
    .defined(good)
    .x((p) => x(p.year))
    .y((p) => y(p.area_km2 ?? 0))(series)
  const bandPath = d3area<SeriesPoint>()
    .defined((p) => good(p) && p.area_err_km2 != null)
    .x((p) => x(p.year))
    .y0((p) => y(Math.max(0, (p.area_km2 ?? 0) - (p.area_err_km2 ?? 0))))
    .y1((p) => y((p.area_km2 ?? 0) + (p.area_err_km2 ?? 0)))(series)

  const trendLine = useMemo(() => {
    if (!trend || defined.length < 2) return null
    // Theil-Sen line passes through the median point.
    const mx = median(defined.map((p) => p.year))
    const my = median(defined.map((p) => p.area_km2))
    const at = (yr: number) => my + trend.slope_km2_per_year * (yr - mx)
    return { x1: x(first), y1: y(Math.max(0, at(first))), x2: x(last), y2: y(Math.max(0, at(last))) }
  }, [trend, defined, x, y, first, last])

  const yTicks = y.ticks(4)
  const xTicks = years.filter((yr) => yr % (width < 420 ? 10 : 5) === 0)
  const hovered = hover != null ? series.find((p) => p.year === hover) : undefined

  function onPointer(event: PointerEvent<SVGSVGElement>) {
    const rect = svgRef.current?.getBoundingClientRect()
    if (!rect) return
    const yr = Math.round(x.invert(event.clientX - rect.left))
    setHover(Math.min(last, Math.max(first, yr)))
  }

  const summary = describe(series, trend)

  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="text-xs text-ink-2">{summary}</p>
        <Segmented
          label="Area history view"
          value={view}
          onChange={setView}
          options={[
            { value: 'chart', label: 'Chart' },
            { value: 'table', label: 'Table' },
          ]}
        />
      </div>

      {view === 'chart' ? (
        <div className="relative">
          <svg
            ref={svgRef}
            width={width}
            height={HEIGHT}
            role="img"
            aria-label={`Lake area by year. ${summary}`}
            className="block touch-none select-none"
            onPointerMove={onPointer}
            onPointerLeave={() => setHover(null)}
          >
            <defs>
              <clipPath id={clipId}>
                <rect x={M.left} y={M.top} width={width - M.left - M.right} height={HEIGHT - M.top - M.bottom} />
              </clipPath>
            </defs>
            {/* Grid and axes */}
            {yTicks.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke="var(--c-grid)" />
                <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tabular fill-muted text-[10px]">
                  {t === 0 ? '0' : t < 0.1 ? t.toFixed(3) : t.toFixed(t < 1 ? 2 : 1)}
                </text>
              </g>
            ))}
            <text x={M.left - 8} y={M.top - 4} textAnchor="end" className="fill-muted text-[10px]">
              km²
            </text>
            <line x1={M.left} x2={width - M.right} y1={y(0)} y2={y(0)} stroke="var(--c-axis)" />
            {xTicks.map((t) => (
              <text key={t} x={x(t)} y={HEIGHT - 8} textAnchor="middle" className="tabular fill-muted text-[10px]">
                {t}
              </text>
            ))}

            {/* Change point and drainage markers */}
            {trend?.change_point_year != null ? (
              <g>
                <line
                  x1={x(trend.change_point_year)}
                  x2={x(trend.change_point_year)}
                  y1={M.top}
                  y2={HEIGHT - M.bottom}
                  stroke="var(--c-ink-2)"
                  strokeDasharray="2 3"
                />
                <text x={x(trend.change_point_year) + 4} y={M.top + 8} className="fill-ink-2 text-[10px]">
                  change point {trend.change_point_year}
                </text>
              </g>
            ) : null}
            {trend?.drainage_years.map((yr) => (
              <text key={yr} x={x(yr)} y={HEIGHT - M.bottom - 6} textAnchor="middle" className="fill-ink text-[11px]">
                ▼
              </text>
            ))}

            <g clipPath={`url(#${clipId})`}>
              {bandPath ? <path d={bandPath} fill="var(--c-band)" /> : null}
              {trendLine ? <line {...trendLine} stroke="var(--c-ink-2)" strokeWidth={1.25} strokeDasharray="5 4" opacity={0.8} /> : null}
              {linePath ? <path d={linePath} fill="none" stroke="var(--c-series-1)" strokeWidth={2} strokeLinejoin="round" /> : null}
            </g>

            {/* Active (time-lapse) year */}
            {activeYear != null ? (
              <line x1={x(activeYear)} x2={x(activeYear)} y1={M.top} y2={HEIGHT - M.bottom} stroke="var(--c-accent)" strokeWidth={1.5} />
            ) : null}

            {/* Observations */}
            {defined.map((p) => {
              const cx = x(p.year)
              const cy = y(p.area_km2)
              const s2 = p.sensors.includes('sentinel2')
              const hollow = p.quality !== 'good'
              const common = {
                fill: hollow ? 'var(--c-surface)' : 'var(--c-series-1)',
                stroke: hollow ? 'var(--c-series-1)' : 'var(--c-surface)',
                strokeWidth: hollow ? 1.5 : 1.25,
              }
              return s2 ? (
                <rect key={p.year} x={cx - 4} y={cy - 4} width={8} height={8} rx={1.5} {...common} />
              ) : (
                <circle key={p.year} cx={cx} cy={cy} r={4.25} {...common} />
              )
            })}

            {/* Crosshair */}
            {hovered ? (
              <line
                x1={x(hovered.year)}
                x2={x(hovered.year)}
                y1={M.top}
                y2={HEIGHT - M.bottom}
                stroke="var(--c-ink-2)"
                strokeWidth={1}
                opacity={0.5}
              />
            ) : null}
          </svg>

          {hovered ? <HoverCard point={hovered} left={x(hovered.year)} width={width} /> : null}

          <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-2">
            <Key shape="circle">Landsat only</Key>
            <Key shape="square">incl. Sentinel-2</Key>
            <Key shape="hollow">partly observed</Key>
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-4 rounded-sm" style={{ background: 'var(--c-band)' }} /> ± area uncertainty
            </span>
            {trend ? (
              <span className="inline-flex items-center gap-1.5">
                <svg width="16" height="4" aria-hidden>
                  <line x1="0" x2="16" y1="2" y2="2" stroke="var(--c-ink-2)" strokeDasharray="4 3" />
                </svg>
                trend
              </span>
            ) : null}
          </div>
        </div>
      ) : (
        <SeriesTable series={series} />
      )}
    </div>
  )
}

function HoverCard({ point, left, width }: { point: SeriesPoint; left: number; width: number }) {
  const flip = left > width * 0.6
  return (
    <div
      className="pointer-events-none absolute top-1 z-10 w-48 rounded-lg border border-line bg-surface px-2.5 py-2 text-xs shadow-panel"
      style={flip ? { right: width - left + 10 } : { left: left + 10 }}
    >
      <div className="font-semibold">{point.year}</div>
      {point.area_km2 == null ? (
        <div className="mt-1 text-ink-2">Not observed well enough</div>
      ) : (
        <dl className="tabular mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5">
          <dt className="text-muted">Area</dt>
          <dd className="text-right">
            {fmtArea(point.area_km2)}
            {point.area_err_km2 != null ? <span className="text-muted"> ±{point.area_err_km2.toFixed(3)}</span> : null}
          </dd>
          <dt className="text-muted">Observed</dt>
          <dd className="text-right">{fmtPercent(point.observed_share * 100)}</dd>
          <dt className="text-muted">Clear looks</dt>
          <dd className="text-right">{fmtNumber(point.looks, 1)}</dd>
          <dt className="text-muted">Sensors</dt>
          <dd className="text-right">{point.sensors.map((s) => (s === 'landsat' ? 'Landsat' : 'Sentinel-2')).join(', ')}</dd>
        </dl>
      )}
    </div>
  )
}

function Key({ shape, children }: { shape: 'circle' | 'square' | 'hollow'; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="10" height="10" aria-hidden>
        {shape === 'square' ? (
          <rect x="1" y="1" width="8" height="8" rx="1.5" fill="var(--c-series-1)" />
        ) : (
          <circle
            cx="5"
            cy="5"
            r="4"
            fill={shape === 'hollow' ? 'var(--c-surface)' : 'var(--c-series-1)'}
            stroke="var(--c-series-1)"
            strokeWidth={shape === 'hollow' ? 1.5 : 0}
          />
        )}
      </svg>
      {children}
    </span>
  )
}

function SeriesTable({ series }: { series: SeriesPoint[] }) {
  return (
    <div className="scrollbar-thin max-h-64 overflow-y-auto rounded-lg border border-line">
      <table className="tabular w-full text-xs">
        <thead className="sticky top-0 bg-surface-2 text-left text-muted">
          <tr>
            <th className="px-2.5 py-1.5 font-medium">Year</th>
            <th className="px-2.5 py-1.5 text-right font-medium">Area (km²)</th>
            <th className="px-2.5 py-1.5 text-right font-medium">±</th>
            <th className="px-2.5 py-1.5 text-right font-medium">Observed</th>
            <th className="px-2.5 py-1.5 font-medium">Quality</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {[...series].reverse().map((p) => (
            <tr key={p.year}>
              <td className="px-2.5 py-1">{p.year}</td>
              <td className="px-2.5 py-1 text-right">{p.area_km2 == null ? '–' : p.area_km2.toFixed(3)}</td>
              <td className="px-2.5 py-1 text-right text-muted">{p.area_err_km2 == null ? '–' : p.area_err_km2.toFixed(3)}</td>
              <td className="px-2.5 py-1 text-right">{fmtPercent(p.observed_share * 100)}</td>
              <td className="px-2.5 py-1 text-ink-2">{p.quality}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b)
  const mid = Math.floor(s.length / 2)
  return s.length % 2 ? (s[mid] ?? 0) : ((s[mid - 1] ?? 0) + (s[mid] ?? 0)) / 2
}

function describe(series: SeriesPoint[], trend: Trend | null): string {
  const good = series.filter((p) => p.area_km2 != null && p.quality === 'good')
  if (good.length < 2) return 'Too few good observations to describe a trend.'
  const firstPt = good[0] as Defined
  const lastPt = good[good.length - 1] as Defined
  const parts = [`${fmtArea(firstPt.area_km2)} in ${firstPt.year} → ${fmtArea(lastPt.area_km2)} in ${lastPt.year}.`]
  if (trend) {
    const perDecade = trend.slope_km2_per_year * 10
    parts.push(
      trend.significant
        ? `Trend ${perDecade >= 0 ? '+' : '−'}${Math.abs(perDecade).toFixed(3)} km² per decade (p ${trend.p_value < 0.001 ? '< 0.001' : `= ${trend.p_value.toFixed(3)}`}).`
        : 'No significant trend.',
    )
  }
  return parts.join(' ')
}
