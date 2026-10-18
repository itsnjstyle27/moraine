import { Building2, Factory, Home, Landmark, MapPin, Route, Waves } from 'lucide-react'
import type { ArrivalPoint, FloodScenario } from '@/data/schema.gen'
import { fmtDischarge, fmtDistance, fmtDuration, fmtNumber, fmtVolume } from '@/lib/format'
import { Stat } from '@/components/ui/primitives'

const KIND: Record<ArrivalPoint['kind'], { label: string; icon: typeof Home }> = {
  town: { label: 'Town', icon: Building2 },
  village: { label: 'Village', icon: Home },
  dam: { label: 'Dam', icon: Landmark },
  hydropower: { label: 'Hydropower', icon: Factory },
  bridge: { label: 'Bridge', icon: Route },
  road: { label: 'Road', icon: Route },
}

interface Props {
  flood: FloodScenario
  showOnMap: boolean
  onShowOnMap: (show: boolean) => void
  onFocus?: (point: ArrivalPoint) => void
}

export function FloodPanel({ flood, showOnMap, onShowOnMap, onFocus }: Props) {
  const [qLow, qMid, qHigh] = flood.peak_discharge_m3s
  return (
    <div className="space-y-4">
      <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-line bg-surface-2 px-3 py-2 text-[13px]">
        <span className="flex items-center gap-2 font-medium">
          <Waves className="h-4 w-4 text-accent" /> Show flood path on the map
        </span>
        <input
          type="checkbox"
          checked={showOnMap}
          onChange={(e) => onShowOnMap(e.target.checked)}
          className="h-4 w-4 accent-[var(--c-accent)]"
        />
      </label>

      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <Stat
          label="Water released"
          value={fmtVolume(flood.released_mcm)}
          hint={`lake holds ${fmtNumber(flood.volume_mcm[1], 1)} (${fmtNumber(flood.volume_mcm[0], 1)}–${fmtNumber(flood.volume_mcm[2], 1)})`}
        />
        <Stat
          label="Peak at the breach"
          value={fmtDischarge(qMid)}
          hint={`range ${fmtDischarge(qLow)} – ${fmtDischarge(qHigh)} (worst case)`}
        />
        <Stat label="Damaging reach" value={fmtDistance(flood.reach_km)} hint={`path traced for ${fmtDistance(flood.path_length_km)}`} />
        <Stat
          label="Exposed"
          value={`${fmtNumber(flood.buildings_exposed)} buildings`}
          hint={`${flood.bridges_exposed} bridges · ${flood.hydropower_exposed} hydropower · ${fmtNumber(flood.roads_km_exposed, 1)} km road`}
        />
      </div>

      <div>
        <h4 className="mb-2 text-[11px] font-semibold tracking-[0.08em] text-muted uppercase">Simulated arrival of the flood front</h4>
        {flood.arrivals.length === 0 ? (
          <p className="text-sm text-ink-2">No named settlements or infrastructure inside the simulated inundation.</p>
        ) : (
          <ol className="relative space-y-0 border-l border-line pl-4">
            {flood.arrivals.map((a) => {
              const meta = KIND[a.kind]
              const Icon = meta.icon
              return (
                <li key={`${a.name}-${a.distance_km}`} className="relative py-1.5">
                  <span className="absolute top-3 -left-[21px] h-2.5 w-2.5 rounded-full border-2 border-surface bg-series-1" aria-hidden />
                  <button
                    type="button"
                    onClick={() => onFocus?.(a)}
                    className="flex w-full items-start justify-between gap-3 rounded-md px-1.5 py-1 text-left hover:bg-surface-2"
                  >
                    <span className="min-w-0">
                      <span className="flex items-center gap-1.5 text-[13px] font-medium">
                        <Icon className="h-3.5 w-3.5 shrink-0 text-muted" aria-hidden />
                        <span className="truncate">{a.name}</span>
                      </span>
                      <span className="tabular block text-[11px] text-ink-2">
                        {meta.label} · {fmtDistance(a.distance_km)} downstream · peak {fmtDischarge(a.peak_discharge_m3s)}
                        {a.flow_depth_m != null ? ` · ~${fmtNumber(a.flow_depth_m, 0)} m deep` : ''}
                      </span>
                    </span>
                    <span className="tabular shrink-0 text-right text-[13px] font-semibold">{fmtDuration(a.arrival_min)}</span>
                  </button>
                </li>
              )
            })}
          </ol>
        )}
      </div>

      <p className="flex gap-2 text-xs leading-relaxed text-ink-2">
        <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
        Times are from the start of the outburst. The scenario releases part of the estimated volume, routes the flood with Muskingum–Cunge
        over 250 m reaches and estimates depth and width from 30 m terrain. It shows where the water would go and roughly how fast, not a
        forecast of a specific event.
      </p>
    </div>
  )
}
