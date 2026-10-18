import { ArrowRight, Hourglass } from 'lucide-react'
import { Link } from 'react-router'
import { useGeoJson, useReplay } from '@/data/api'
import { cn } from '@/lib/cn'
import { fmtArea, fmtDate, fmtNumber, lakeLabel } from '@/lib/format'
import { Notice, Panel, SectionTitle, Skeleton } from '@/components/ui/primitives'
import { TierBadge } from '@/components/ui/TierBadge'
import { TimelapsePlayer } from '@/features/lake/TimelapsePlayer'
import { ReplayMap } from '@/features/replay/ReplayMap'

export default function ReplayPage() {
  const { data: replay, isLoading, error } = useReplay()
  const { data: simulated } = useGeoJson(replay?.simulated_geometry_url)
  const { data: scar } = useGeoJson(replay?.observed_scar_url)

  if (isLoading) {
    return (
      <div className="mx-auto max-w-4xl space-y-4 p-6">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-24" />
        <Skeleton className="h-80" />
      </div>
    )
  }
  if (error || !replay) {
    return (
      <Notice title="The replay has not been generated yet" icon={<Hourglass className="h-6 w-6" />} className="h-full">
        Run <code className="font-mono">moraine replay</code> to build it.
      </Notice>
    )
  }

  const metric = (name: string) => replay.comparisons.find((c) => c.metric === name)
  const areaBefore = metric('Lake area before the outburst')
  const areaAfter = metric('Lake area after the outburst')
  const travel = metric('Wave travel time to Chungthang')
  const scarShare = metric('Scar inside the simulated inundation')

  return (
    <div className="h-full overflow-y-auto">
      <article className="mx-auto max-w-4xl px-4 pt-8 pb-16 sm:px-6">
        <header>
          <p className="text-xs font-semibold tracking-[0.12em] text-accent uppercase">Case study · {fmtDate(replay.event_date)}</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
            Would Moraine have flagged {replay.lake_name}?
          </h1>
          <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-ink-2">
            In the early hours of 4 October 2023 the moraine of {replay.lake_name}, a glacial lake in North Sikkim, failed. The flood swept
            down the Teesta valley and destroyed the Teesta-III dam at Chungthang. This page reruns the whole pipeline with only the
            satellite images taken up to {fmtDate(replay.cutoff_date)}, then compares its simulated flood with the scar the real one left.
          </p>
        </header>

        <div className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Headline label="Pre-event risk rank" value={`${replay.pre_event_rank} of ${replay.lakes_ranked}`}>
            <TierBadge tier={replay.pre_event_tier} compact />
          </Headline>
          <Headline
            label="Lake area, before → after"
            value={
              replay.area_after_km2 != null
                ? `${fmtArea(replay.area_before_km2)} → ${fmtArea(replay.area_after_km2)}`
                : fmtArea(replay.area_before_km2)
            }
            hint={
              areaBefore?.observed != null && areaAfter?.observed != null
                ? `Planet imagery: ${fmtArea(areaBefore.observed)} → ${fmtArea(areaAfter.observed)}`
                : undefined
            }
          />
          <Headline
            label="Flood peak to Chungthang"
            value={travel?.simulated != null ? `${fmtNumber(travel.simulated, 0)} min` : '–'}
            hint={travel?.observed != null ? `reported: about ${fmtNumber(travel.observed, 0)} min` : undefined}
          />
          <Headline
            label="Scar inside simulation"
            value={scarShare?.simulated != null ? `${fmtNumber(scarShare.simulated, 0)}%` : '–'}
            hint={
              replay.released_mcm_estimate != null ? `blind release ${fmtNumber(replay.released_mcm_estimate, 0)} million m³` : undefined
            }
          />
        </div>

        <section className="mt-12 grid gap-6 md:grid-cols-[1fr_1.1fr] md:items-start">
          <div>
            <SectionTitle>1 · The lake, year by year</SectionTitle>
            <p className="mt-2 text-sm leading-relaxed text-ink-2">
              Every autumn composite from the archive, ending with the first clear look after the outburst. The cyan line is the lake
              outline Moraine mapped that year.
            </p>
          </div>
          {replay.frames.length ? <TimelapsePlayer frames={replay.frames} aspect={replay.frame_aspect} /> : null}
        </section>

        <section className="mt-12">
          <SectionTitle>2 · The ranking on {fmtDate(replay.cutoff_date)}</SectionTitle>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-2">
            The ten highest-ranked lakes using only data available before the cutoff. Hazard weights and tier thresholds were not tuned to
            this lake. Two data-quality fixes were found while investigating why it was poorly observed (sensor masks that hide bright
            glacial water, and glacier shorelines counted as unseen); they apply to every lake.
          </p>
          <Panel className="mt-4 overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-surface-2 text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">Rank</th>
                  <th className="px-3 py-2 font-medium">Lake</th>
                  <th className="hidden px-3 py-2 text-right font-medium sm:table-cell">Area</th>
                  <th className="px-3 py-2 text-right font-medium">Risk</th>
                  <th className="px-3 py-2 font-medium">Tier</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {replay.top.map((row) => (
                  <tr key={row.lake_id} className={cn(row.lake_id === replay.lake_id && 'bg-accent-soft')}>
                    <td className="tabular px-3 py-2 text-ink-2">{row.rank}</td>
                    <td className="px-3 py-2 font-medium">
                      {lakeLabel({ id: row.lake_id, name: row.lake_id === replay.lake_id ? replay.lake_name : row.name })}
                    </td>
                    <td className="tabular hidden px-3 py-2 text-right sm:table-cell">{fmtArea(row.area_km2)}</td>
                    <td className="tabular px-3 py-2 text-right">{row.risk_score.toFixed(2)}</td>
                    <td className="px-3 py-2">
                      <TierBadge tier={row.tier} compact />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {replay.pre_event_rank > replay.top.length ? (
              <p className="border-t border-line px-3 py-2 text-xs text-ink-2">
                {replay.lake_name} ranked {replay.pre_event_rank}, outside this list.
              </p>
            ) : null}
          </Panel>
        </section>

        <section className="mt-12">
          <SectionTitle>3 · Simulated flood against the real scar</SectionTitle>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-2">
            The scar is where the valley floor changed between Sentinel-2 images taken before and after the event (vegetation stripped,
            fresh sediment, new water) beyond the change seen over the same weeks of 2022, which removes ordinary seasonal change. The
            simulation knows nothing about it.
          </p>
          <ReplayMap simulated={simulated} scar={scar} className="mt-4 h-[460px]" />
        </section>

        <section className="mt-12">
          <SectionTitle>4 · How close was the model?</SectionTitle>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-2">
            Moraine's numbers against independent observations, where they exist. Reference values are kept in the region configuration,
            separate from the model.
          </p>
          <Panel className="mt-4 divide-y divide-line overflow-hidden">
            <div className="hidden grid-cols-[1.2fr_0.6fr_0.6fr] bg-surface-2 px-4 py-2 text-[11px] font-medium text-muted sm:grid">
              <span>Measure</span>
              <span>Moraine</span>
              <span>Independent</span>
            </div>
            {replay.comparisons.map((c) => (
              <div key={c.metric} className="grid gap-1 px-4 py-3 sm:grid-cols-[1.2fr_0.6fr_0.6fr]">
                <div>
                  <div className="text-sm font-medium">{c.metric}</div>
                  <div className="text-xs text-ink-2">{c.note}</div>
                </div>
                <div className="tabular text-sm">
                  <span className="text-xs text-muted sm:hidden">Moraine </span>
                  {fmtValue(c.simulated, c.unit)}
                </div>
                <div className="tabular text-sm">
                  <span className="text-xs text-muted sm:hidden">Independent </span>
                  {fmtValue(c.observed, c.unit)}
                </div>
              </div>
            ))}
          </Panel>
        </section>

        <section className="mt-12">
          <SectionTitle>What this shows</SectionTitle>
          <ul className="mt-3 space-y-2 text-[15px] leading-relaxed">
            {replay.findings.map((f) => (
              <li key={f} className="flex gap-3">
                <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-accent" aria-hidden />
                <span>{f}</span>
              </li>
            ))}
          </ul>
          <p className="mt-6 text-sm text-ink-2">
            <Link to={`/lakes/${replay.lake_id}`} className="font-medium text-accent hover:underline">
              Open {replay.lake_name} on the map
            </Link>{' '}
            to see its full history and today's profile.
          </p>
        </section>
      </article>
    </div>
  )
}

function fmtValue(value: number | null | undefined, unit: string): string {
  if (value == null) return '–'
  const digits = unit === 'km²' ? 2 : Math.abs(value) < 10 ? 1 : 0
  return `${fmtNumber(value, digits)} ${unit}`
}

function Headline({ label, value, hint, children }: { label: string; value: string; hint?: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-3 py-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="tabular mt-1 text-lg leading-tight font-semibold">{value}</div>
      {hint ? <div className="mt-1 text-xs text-ink-2">{hint}</div> : null}
      {children ? <div className="mt-1.5">{children}</div> : null}
    </div>
  )
}
