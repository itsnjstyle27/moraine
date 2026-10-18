import { ChevronUp, List } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useGeoJson, useLake, useLakes, useManifest } from '@/data/api'
import type { FeatureCollection } from '@/data/geojson'
import type { ArrivalPoint } from '@/data/schema.gen'
import { cn } from '@/lib/cn'
import { DESKTOP_QUERY, useMediaQuery } from '@/lib/useMediaQuery'
import type { RiskTier } from '@/lib/risk'
import { LakeMap } from '@/components/map/LakeMap'
import type { Basemap } from '@/components/map/style'
import { Notice } from '@/components/ui/primitives'
import { LakeProfile } from '@/features/lake/LakeProfile'
import { MapLegend, MapToolbar } from '@/features/map/MapControls'
import { applyFilters, DEFAULT_FILTERS, type SortKey, type WatchlistFilters } from '@/features/watchlist/filters'
import { Watchlist } from '@/features/watchlist/Watchlist'

const DEFAULT_BOUNDS: [number, number, number, number] = [88.0, 27.45, 88.95, 28.15]

function filtersFromParams(params: URLSearchParams): WatchlistFilters {
  const tiers = (params.get('tiers') ?? '').split(',').filter(Boolean) as RiskTier[]
  return {
    ...DEFAULT_FILTERS,
    query: params.get('q') ?? '',
    tiers,
    sort: (params.get('sort') as SortKey) ?? 'risk',
    growingOnly: params.get('growing') === '1',
    glacierContactOnly: params.get('glacier') === '1',
  }
}

function paramsFromFilters(f: WatchlistFilters): Record<string, string> {
  const out: Record<string, string> = {}
  if (f.query) out.q = f.query
  if (f.tiers.length) out.tiers = f.tiers.join(',')
  if (f.sort !== 'risk') out.sort = f.sort
  if (f.growingOnly) out.growing = '1'
  if (f.glacierContactOnly) out.glacier = '1'
  return out
}

export default function ExplorePage() {
  const { lakeId } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const filters = useMemo(() => filtersFromParams(params), [params])
  const setFilters = useCallback((f: WatchlistFilters) => setParams(paramsFromFilters(f), { replace: true }), [setParams])

  const { data: manifest } = useManifest()
  const { data: lakes, isLoading, error } = useLakes()
  const { data: lake } = useLake(lakeId)

  const [basemap, setBasemap] = useState<Basemap>('satellite')
  const [terrain3d, setTerrain3d] = useState(false)
  const [floodOnMap, setFloodOnMap] = useState(true)
  const [activeYear, setActiveYear] = useState<number | undefined>()
  const [sheet, setSheet] = useState<'collapsed' | 'open'>('collapsed')
  const isDesktop = useMediaQuery(DESKTOP_QUERY)

  // Reset per-lake view state when the selection changes (adjusting state during render,
  // React's recommended alternative to an effect for this).
  const [shownLake, setShownLake] = useState(lakeId)
  if (shownLake !== lakeId) {
    setShownLake(lakeId)
    setActiveYear(undefined)
    if (lakeId) setSheet('open')
  }

  const summaries = useMemo(() => lakes?.features.map((f) => f.properties) ?? [], [lakes])
  const filtered = useMemo(() => applyFilters(summaries, filters), [summaries, filters])
  const visibleIds = useMemo(
    () => (filtered.length === summaries.length ? null : new Set(filtered.map((l) => l.id))),
    [filtered, summaries.length],
  )

  const { data: flood } = useGeoJson(floodOnMap && lake?.flood ? lake.flood.geometry_url : null)
  const { data: yearlyOutlines } = useGeoJson(lake && activeYear != null ? lake.outlines_url : null)
  const compareOutline = useMemo<FeatureCollection | null>(() => {
    if (!yearlyOutlines || activeYear == null) return null
    return { type: 'FeatureCollection', features: yearlyOutlines.features.filter((f) => f.properties.year === activeYear) }
  }, [yearlyOutlines, activeYear])

  const bounds: [number, number, number, number] = manifest
    ? [
        manifest.region.mapping_bbox.west,
        manifest.region.mapping_bbox.south,
        manifest.region.mapping_bbox.east,
        manifest.region.mapping_bbox.north,
      ]
    : DEFAULT_BOUNDS

  const select = useCallback((id: string) => navigate({ pathname: `/lakes/${id}`, search: params.toString() }), [navigate, params])
  const close = useCallback(() => navigate({ pathname: '/', search: params.toString() }), [navigate, params])
  const [focus, setFocus] = useState<{ lon: number; lat: number } | null>(null)
  const focusPoint = useCallback((point: ArrivalPoint) => {
    setFloodOnMap(true)
    setFocus({ lon: point.lon, lat: point.lat })
    setSheet('collapsed')
  }, [])

  if (error) {
    return (
      <Notice title="The lake data could not be loaded" className="h-full">
        Run <code className="font-mono">moraine export</code> to generate <code className="font-mono">web/public/data</code>, then reload.
      </Notice>
    )
  }

  const watchlist = (
    <Watchlist
      manifest={manifest}
      lakes={summaries}
      filtered={filtered}
      filters={filters}
      onFilters={setFilters}
      selectedId={lakeId}
      loading={isLoading}
    />
  )
  const profile = lakeId ? (
    <LakeProfile
      key={lakeId}
      lakeId={lakeId}
      onClose={close}
      floodOnMap={floodOnMap}
      onFloodOnMap={setFloodOnMap}
      activeYear={activeYear}
      onYear={setActiveYear}
      onFocusPoint={focusPoint}
      className="h-full"
    />
  ) : null

  return (
    <div className="flex h-full min-h-0">
      {isDesktop ? (
        <aside className="w-[360px] shrink-0 border-r border-line bg-surface" aria-label="Watchlist">
          {watchlist}
        </aside>
      ) : null}

      <div className="relative min-w-0 flex-1">
        <LakeMap
          lakes={lakes}
          visibleIds={visibleIds}
          selectedId={lakeId}
          onSelect={select}
          flood={floodOnMap ? (flood ?? null) : null}
          compareOutline={compareOutline}
          focus={focus}
          bounds={bounds}
          padding={{ top: 60, right: 60, bottom: 60, left: 60 }}
          basemap={basemap}
          terrain3d={terrain3d}
        />
        <MapToolbar
          basemap={basemap}
          onBasemap={setBasemap}
          terrain3d={terrain3d}
          onTerrain3d={setTerrain3d}
          className="absolute top-3 left-3 z-10"
        />
        <MapLegend showFlood={Boolean(floodOnMap && lake?.flood)} className="absolute bottom-8 left-3 z-10 hidden sm:block" />
      </div>

      {isDesktop && profile ? (
        <aside className="w-[440px] shrink-0 border-l border-line bg-surface" aria-label="Lake profile">
          {profile}
        </aside>
      ) : null}

      {/* Phones and tablets: one bottom sheet that shows the profile or the list. Only one
          layout is mounted, so the profile never renders twice. */}
      {isDesktop ? null : (
        <div
          className={cn(
            'fixed inset-x-0 bottom-0 z-20 flex flex-col rounded-t-2xl border-t border-line bg-surface shadow-panel transition-[height] duration-300 lg:hidden',
            sheet === 'open' ? 'h-[62vh]' : 'h-14',
          )}
        >
          <button
            type="button"
            onClick={() => setSheet(sheet === 'open' ? 'collapsed' : 'open')}
            className="flex h-14 shrink-0 items-center justify-between px-4 text-sm font-medium"
            aria-expanded={sheet === 'open'}
          >
            <span className="flex items-center gap-2">
              <List className="h-4 w-4" />
              {lakeId ? 'Lake profile' : `Watchlist${summaries.length ? ` · ${summaries.length} lakes` : ''}`}
            </span>
            <ChevronUp className={cn('h-4 w-4 transition-transform', sheet === 'open' && 'rotate-180')} />
          </button>
          {sheet === 'open' ? <div className="min-h-0 flex-1 overflow-hidden">{profile ?? watchlist}</div> : null}
        </div>
      )}
    </div>
  )
}
