import { ArrowDown, ExternalLink } from 'lucide-react'
import { useManifest, useValidation } from '@/data/api'
import type { MetricRow } from '@/data/schema.gen'
import { fmtNumber } from '@/lib/format'
import { Panel, SectionTitle, Skeleton } from '@/components/ui/primitives'

const STAGES = [
  {
    title: 'Pick the clearest images',
    body: 'Every post-monsoon season (1 Sep – 15 Nov) since 1988, Landsat and Sentinel-2 passes are screened for cloud and chosen greedily until each pixel has several clear looks.',
  },
  {
    title: 'Find water in every image',
    body: 'A gradient-boosted classifier (trained on Nepal lake outlines, never on the test region) labels water pixel by pixel. Cloud, cloud shadow, snow and terrain shadow computed from the sun angle are masked; bright silty water wrongly flagged as cloud is recovered.',
  },
  {
    title: 'Turn looks into yearly lakes',
    body: 'A pixel is lake if most of its clear looks that year say water. Lakes keep a stable ID across years; each lake-year records how much of its shoreline was actually seen.',
  },
  {
    title: 'Measure change',
    body: 'Area series with shoreline-based uncertainty, Theil–Sen trends with Mann–Kendall significance, change points (BIC) and sudden drainage.',
  },
  {
    title: 'Score hazard and simulate floods',
    body: 'Six explainable factors (volume, growth, glacier contact, steep slopes above, outlet steepness, lakes upstream). Floods are routed down the DEM with Manning hydraulics and Muskingum–Cunge, then crossed with buildings and OpenStreetMap assets.',
  },
  {
    title: 'Rank and publish',
    body: 'A risk matrix of hazard and exposure gives the tier; the geometric mean gives the rank. Everything here is exported as static, typed data.',
  },
]

const LIMITATIONS = [
  'A screening tool, not a warning system: it ranks which lakes deserve attention, not when one will burst. Triggers such as rock and ice avalanches are not predictable from these data.',
  '30 m pixels blur shorelines: lakes under about 0.01 km² are unreliable and the area of small lakes carries ±15–25% uncertainty.',
  'Before 2013 many seasons have only one or two clear looks; years in which a lake was not seen clearly are shown as gaps, not guessed.',
  'Lake volume comes from an area–volume relation with roughly a factor-of-two uncertainty; peak discharge relations disagree by more than that, so a range is reported.',
  'Flood depths come from a 30 m DEM that cannot see the river channel below the water surface; widths and arrival times are approximate.',
  'Building footprints and OpenStreetMap are incomplete in remote valleys, so exposure is a lower bound.',
]

export default function MethodsPage() {
  const { data: manifest } = useManifest()
  const { data: validation, isLoading } = useValidation()

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 pt-8 pb-16 sm:px-6">
        <h1 className="text-2xl font-semibold tracking-tight">Methods & data</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-2">
          How Moraine builds its watchlist, how well each step holds up against independent data, and what it cannot tell you. Every number
          on this page is produced by a script in the repository's <code className="font-mono text-xs">experiments/</code> folder.
        </p>

        <section className="mt-10">
          <SectionTitle>Pipeline</SectionTitle>
          <ol className="mt-4 space-y-0">
            {STAGES.map((s, i) => (
              <li key={s.title}>
                <Panel className="px-4 py-3 shadow-none">
                  <div className="flex items-baseline gap-3">
                    <span className="tabular text-xs font-semibold text-accent">{String(i + 1).padStart(2, '0')}</span>
                    <div>
                      <h3 className="text-sm font-semibold">{s.title}</h3>
                      <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{s.body}</p>
                    </div>
                  </div>
                </Panel>
                {i < STAGES.length - 1 ? (
                  <div className="flex justify-center py-1 text-line-strong" aria-hidden>
                    <ArrowDown className="h-4 w-4" />
                  </div>
                ) : null}
              </li>
            ))}
          </ol>
        </section>

        <section className="mt-12">
          <SectionTitle>Validation</SectionTitle>
          {isLoading ? (
            <Skeleton className="mt-4 h-40" />
          ) : !validation ? (
            <p className="mt-3 text-sm text-ink-2">Validation results have not been exported yet.</p>
          ) : (
            <div className="mt-4 space-y-6">
              {validation.sections.map((section) => (
                <Panel key={section.key} className="overflow-hidden shadow-none">
                  <div className="border-b border-line px-4 py-3">
                    <h3 className="text-sm font-semibold">{section.title}</h3>
                    <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{section.summary}</p>
                  </div>
                  <table className="w-full text-sm">
                    <tbody className="divide-y divide-line">
                      {section.rows.map((row) => (
                        <MetricTableRow key={row.label} row={row} />
                      ))}
                    </tbody>
                  </table>
                </Panel>
              ))}
            </div>
          )}
        </section>

        <section className="mt-12">
          <SectionTitle>Limitations</SectionTitle>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-2">
            {LIMITATIONS.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </section>

        <section className="mt-12">
          <SectionTitle>Data sources</SectionTitle>
          <ul className="mt-3 divide-y divide-line rounded-xl border border-line bg-surface">
            {manifest?.attributions.map((a) => (
              <li key={a.name} className="flex items-start justify-between gap-4 px-4 py-3">
                <div className="min-w-0">
                  <div className="text-sm font-medium">{a.name}</div>
                  <div className="text-xs text-ink-2">
                    {a.role} · {a.citation}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="rounded-md border border-line px-1.5 py-0.5 text-[11px] text-ink-2">{a.licence}</span>
                  <a
                    href={a.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-muted hover:text-accent"
                    aria-label={`${a.name} website`}
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </li>
            )) ?? <Skeleton className="h-40" />}
          </ul>
        </section>

        <section className="mt-12">
          <SectionTitle>Reproduce it</SectionTitle>
          <pre className="mt-3 overflow-x-auto rounded-xl border border-line bg-surface-2 p-4 font-mono text-[12px] leading-relaxed text-ink">
            {[
              'pip install -e ".[dev]"',
              'moraine references        # published reference datasets',
              'moraine scenes            # pick clear acquisitions, 1988-2025',
              'moraine train-water       # classifier, trained on Nepal (Khumbu)',
              'moraine water --method gbm',
              'moraine lakes --method gbm && moraine series',
              'moraine exposure && moraine assess',
              'moraine replay            # South Lhonak 2023',
              'python experiments/evaluate_mapping.py',
              'moraine export',
            ].join('\n')}
          </pre>
          {manifest ? (
            <p className="mt-2 text-xs text-muted">
              This build: pipeline {manifest.pipeline_version}, configuration {manifest.config_hash},{' '}
              {fmtNumber(manifest.stats.acquisitions)} acquisitions over {manifest.stats.years_observed} seasons.
            </p>
          ) : null}
        </section>
      </div>
    </div>
  )
}

/** Counts as integers, percentages to one decimal, scores (0-1) to three decimals. */
function metricDigits(value: number, unit: string): number {
  if (Number.isInteger(value)) return 0
  if (unit === '%') return 1
  if (Math.abs(value) < 1) return 3
  return Math.abs(value) < 100 ? 1 : 0
}

function MetricTableRow({ row }: { row: MetricRow }) {
  const value =
    row.value == null ? '–' : `${fmtNumber(row.value, metricDigits(row.value, row.unit ?? ''))}${row.unit ? ` ${row.unit}` : ''}`
  return (
    <tr>
      <td className="px-4 py-2 align-top">
        <div className="text-[13px]">{row.label}</div>
        {row.detail ? <div className="text-xs text-muted">{row.detail}</div> : null}
      </td>
      <td className="tabular px-4 py-2 text-right align-top text-[13px] font-semibold whitespace-nowrap">{value}</td>
    </tr>
  )
}
