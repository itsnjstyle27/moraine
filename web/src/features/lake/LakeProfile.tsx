import { Check, Download, Link2, Mountain, X } from 'lucide-react'
import { useState } from 'react'
import { dataUrl, useLake } from '@/data/api'
import type { ArrivalPoint } from '@/data/schema.gen'
import { cn } from '@/lib/cn'
import { fmtArea, fmtChange, fmtCoord, fmtElevation, fmtSigned, fmtVolume, lakeLabel } from '@/lib/format'
import { tierMeta } from '@/lib/risk'
import { useElementWidth } from '@/lib/useElementWidth'
import { Button, Notice, SectionTitle, Skeleton, Stat, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip } from '@/components/ui/primitives'
import { TierBadge } from '@/components/ui/TierBadge'
import { AreaChart } from './AreaChart'
import { FloodPanel } from './FloodPanel'
import { HazardBreakdown } from './HazardBreakdown'
import { TimelapsePlayer } from './TimelapsePlayer'

interface Props {
  lakeId: string
  onClose: () => void
  floodOnMap: boolean
  onFloodOnMap: (show: boolean) => void
  activeYear?: number
  onYear: (year: number | undefined) => void
  onFocusPoint?: (point: ArrivalPoint) => void
  className?: string
}

export function LakeProfile({ lakeId, onClose, floodOnMap, onFloodOnMap, activeYear, onYear, onFocusPoint, className }: Props) {
  const { data: lake, isLoading, error } = useLake(lakeId)
  const [chartRef, chartWidth] = useElementWidth<HTMLDivElement>(380)
  const [copied, setCopied] = useState(false)

  if (isLoading) {
    return (
      <div className={cn('space-y-3 p-4', className)} aria-busy>
        <Skeleton className="h-7 w-2/3" />
        <Skeleton className="h-4 w-1/2" />
        <Skeleton className="h-24" />
        <Skeleton className="h-56" />
      </div>
    )
  }
  if (error || !lake) {
    return (
      <div className={className}>
        <Notice title="Lake not found" icon={<Mountain className="h-6 w-6" />}>
          There is no lake with the ID <span className="font-mono">{lakeId}</span> in this dataset.
        </Notice>
      </div>
    )
  }

  const s = lake.summary
  const meta = tierMeta(s.tier)
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className={cn('flex min-h-0 flex-col', className)}>
      {/* Header */}
      <div className="border-b border-line px-4 pt-4 pb-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-lg leading-tight font-semibold tracking-tight">{lakeLabel(s)}</h2>
            </div>
            <p className="mt-0.5 truncate text-xs text-ink-2">
              {s.name ? <span className="font-mono">{s.id} · </span> : null}
              {fmtCoord(s.lat, s.lon)} · {fmtElevation(s.elevation_m)}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-0.5">
            <Tooltip content={copied ? 'Copied' : 'Copy link to this lake'}>
              <Button size="icon" variant="ghost" aria-label="Copy link" onClick={copyLink}>
                {copied ? <Check className="h-4 w-4" /> : <Link2 className="h-4 w-4" />}
              </Button>
            </Tooltip>
            <Button size="icon" variant="ghost" aria-label="Close lake profile" onClick={onClose}>
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <TierBadge tier={s.tier} />
          <span className="text-xs text-ink-2">
            Rank {s.risk_rank} · {meta.description}
          </span>
        </div>
      </div>

      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
        {/* Key numbers */}
        <div className="grid grid-cols-2 gap-x-4 gap-y-3 border-b border-line px-4 py-3">
          <Stat
            label={`Area (${s.area_year})`}
            value={fmtArea(s.area_km2)}
            hint={s.first_area_km2 != null ? `${fmtArea(s.first_area_km2)} in ${s.first_year}` : 'first seen recently'}
          />
          <Stat
            label="Change"
            value={s.change_pct != null ? fmtChange(s) : 'new lake'}
            hint={s.first_year ? `since ${s.first_year}` : undefined}
          />
          <Stat
            label="Trend"
            value={s.trend_km2_per_decade != null ? `${fmtSigned(s.trend_km2_per_decade, 3)} km²` : '–'}
            hint={
              s.trend_km2_per_decade != null
                ? `per decade · ${s.trend_significant ? 'significant' : 'not significant'}`
                : 'too few good years'
            }
          />
          <Stat
            label="Volume (est.)"
            value={fmtVolume(s.volume_mcm)}
            hint={s.glacier_contact ? 'in contact with a glacier' : 'not touching a glacier'}
          />
        </div>

        <Tabs defaultValue="overview" className="px-4 pt-2 pb-6">
          <TabsList>
            <TabsTrigger value="overview">History</TabsTrigger>
            <TabsTrigger value="hazard">Hazard</TabsTrigger>
            <TabsTrigger value="flood">Flood scenario</TabsTrigger>
            <TabsTrigger value="data">Data</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="space-y-5 pt-4 outline-none">
            {lake.frames.length ? (
              <section className="space-y-2">
                <SectionTitle aside={`${lake.frames.length} years`}>Time-lapse</SectionTitle>
                <TimelapsePlayer frames={lake.frames} aspect={lake.frame_aspect} year={activeYear} onYear={onYear} />
              </section>
            ) : null}
            <section className="space-y-2">
              <SectionTitle>Area every autumn</SectionTitle>
              <div ref={chartRef}>
                <AreaChart series={lake.series} trend={lake.trend} activeYear={activeYear} width={chartWidth} />
              </div>
            </section>
          </TabsContent>

          <TabsContent value="hazard" className="pt-4 outline-none">
            <HazardBreakdown factors={lake.hazard} summary={s} />
          </TabsContent>

          <TabsContent value="flood" className="pt-4 outline-none">
            {lake.flood ? (
              <FloodPanel flood={lake.flood} showOnMap={floodOnMap} onShowOnMap={onFloodOnMap} onFocus={onFocusPoint} />
            ) : (
              <Notice title="No flood scenario">This lake is too small for a meaningful outburst scenario.</Notice>
            )}
          </TabsContent>

          <TabsContent value="data" className="space-y-4 pt-4 outline-none">
            {lake.notes.length ? (
              <ul className="list-disc space-y-1 pl-5 text-[13px] text-ink-2">
                {lake.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            ) : null}
            <QualitySummary series={lake.series} />
            <div className="space-y-1.5">
              <SectionTitle>Download</SectionTitle>
              <DownloadLink href={dataUrl(`lakes/${s.id}.json`)} label="Lake profile (JSON)" />
              <DownloadLink href={dataUrl(lake.outlines_url)} label="Yearly outlines (GeoJSON)" />
              {lake.flood ? <DownloadLink href={dataUrl(lake.flood.geometry_url)} label="Flood path and inundation (GeoJSON)" /> : null}
            </div>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  )
}

function QualitySummary({ series }: { series: { quality: string }[] }) {
  const counts = { good: 0, partial: 0, missing: 0 } as Record<string, number>
  for (const p of series) counts[p.quality] = (counts[p.quality] ?? 0) + 1
  const total = series.length || 1
  return (
    <div className="space-y-1.5">
      <SectionTitle>Observation quality</SectionTitle>
      <div className="flex h-2.5 overflow-hidden rounded-full bg-surface-3" aria-hidden>
        <div className="h-full bg-series-1" style={{ width: `${((counts.good ?? 0) / total) * 100}%` }} />
        <div className="h-full bg-series-1/45" style={{ width: `${((counts.partial ?? 0) / total) * 100}%` }} />
      </div>
      <p className="text-xs text-ink-2">
        {counts.good} good, {counts.partial} partly observed and {counts.missing} missing years out of {series.length}. Missing years are
        cloud, shadow or snow over the lake in every look that season.
      </p>
    </div>
  )
}

function DownloadLink({ href, label }: { href: string; label: string }) {
  return (
    <a href={href} download className="flex items-center gap-2 rounded-md px-1.5 py-1 text-[13px] text-accent hover:bg-surface-2">
      <Download className="h-3.5 w-3.5" aria-hidden /> {label}
    </a>
  )
}
