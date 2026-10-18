import { Box, Map as MapIcon, Satellite } from 'lucide-react'
import { cn } from '@/lib/cn'
import { TIERS } from '@/lib/risk'
import { Segmented } from '@/components/ui/primitives'
import { TierGlyph } from '@/components/ui/TierBadge'
import type { Basemap } from '@/components/map/style'

export function MapToolbar({
  basemap,
  onBasemap,
  terrain3d,
  onTerrain3d,
  className,
}: {
  basemap: Basemap
  onBasemap: (b: Basemap) => void
  terrain3d: boolean
  onTerrain3d: (on: boolean) => void
  className?: string
}) {
  return (
    <div className={cn('flex items-center gap-2', className)}>
      <Segmented
        label="Basemap"
        value={basemap}
        onChange={onBasemap}
        className="bg-overlay shadow-panel backdrop-blur"
        options={[
          {
            value: 'satellite',
            label: (
              <span className="flex items-center gap-1">
                <Satellite className="h-3.5 w-3.5" /> Satellite
              </span>
            ),
            title: 'Sentinel-2 cloudless 2024',
          },
          {
            value: 'map',
            label: (
              <span className="flex items-center gap-1">
                <MapIcon className="h-3.5 w-3.5" /> Map
              </span>
            ),
            title: 'Street map with hillshade',
          },
        ]}
      />
      <button
        type="button"
        aria-pressed={terrain3d}
        onClick={() => onTerrain3d(!terrain3d)}
        className={cn(
          'inline-flex h-[30px] items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium shadow-panel backdrop-blur transition-colors',
          terrain3d ? 'border-accent bg-accent text-accent-ink' : 'border-line bg-overlay text-ink-2 hover:text-ink',
        )}
      >
        <Box className="h-3.5 w-3.5" /> 3D terrain
      </button>
    </div>
  )
}

export function MapLegend({ showFlood, className }: { showFlood: boolean; className?: string }) {
  return (
    <div className={cn('rounded-xl border border-line bg-overlay px-3 py-2.5 text-[11px] shadow-panel backdrop-blur', className)}>
      <div className="mb-1.5 font-semibold text-ink">Outburst risk</div>
      <ul className="space-y-1">
        {TIERS.map((t) => (
          <li key={t.tier} className="flex items-center gap-2 text-ink-2">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: `var(${t.colorVar})` }} aria-hidden />
            <TierGlyph tier={t.tier} />
            {t.label}
          </li>
        ))}
      </ul>
      {showFlood ? (
        <div className="mt-2 space-y-1 border-t border-line pt-2 text-ink-2">
          <div className="flex items-center gap-2">
            <span className="h-0.5 w-4 rounded bg-[#7cc4ff]" aria-hidden /> Simulated flood path
          </div>
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-4 rounded-sm bg-[#3d8bfd]/40" aria-hidden /> Inundation
          </div>
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full border-2 border-[#06121f] bg-white" aria-hidden /> Arrival time
          </div>
        </div>
      ) : null}
      <div className="mt-2 border-t border-line pt-1.5 text-muted">Dot size shows lake area</div>
    </div>
  )
}
