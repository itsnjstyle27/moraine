import maplibregl, { type GeoJSONSource } from 'maplibre-gl'
import { useEffect, useRef, useState } from 'react'
import type { FeatureCollection } from '@/data/geojson'
import { useTheme } from '@/lib/theme'
import { applyBasemap, baseStyle } from '@/components/map/style'

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

type SourceData = Parameters<GeoJSONSource['setData']>[0]

function boundsOf(fc: FeatureCollection): [number, number, number, number] | null {
  let [w, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity]
  const visit = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === 'number') {
      const [x, y] = c as [number, number]
      w = Math.min(w, x)
      e = Math.max(e, x)
      s = Math.min(s, y)
      n = Math.max(n, y)
    } else if (Array.isArray(c)) c.forEach(visit)
  }
  for (const f of fc.features) visit((f.geometry as { coordinates: unknown }).coordinates)
  return Number.isFinite(w) ? [w, s, e, n] : null
}

/** Simulated inundation and flow path over the flood scar mapped from satellite images. */
export function ReplayMap({
  simulated,
  scar,
  className,
}: {
  simulated?: FeatureCollection
  scar?: FeatureCollection | null
  className?: string
}) {
  const container = useRef<HTMLElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const { theme } = useTheme()

  useEffect(() => {
    if (!container.current) return
    const map = new maplibregl.Map({
      container: container.current,
      style: baseStyle('satellite', theme === 'dark'),
      bounds: [88.1, 27.0, 88.8, 28.0],
      attributionControl: { compact: true },
      cooperativeGestures: true,
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.on('load', () => {
      map.addSource('sim', { type: 'geojson', data: EMPTY })
      map.addSource('scar', { type: 'geojson', data: EMPTY })
      map.addLayer({ id: 'scar-fill', type: 'fill', source: 'scar', paint: { 'fill-color': '#ffb224', 'fill-opacity': 0.75 } })
      map.addLayer({
        id: 'sim-fill',
        type: 'fill',
        source: 'sim',
        filter: ['==', ['get', 'kind'], 'inundation'],
        paint: { 'fill-color': '#3d8bfd', 'fill-opacity': 0.35 },
      })
      map.addLayer({
        id: 'sim-path',
        type: 'line',
        source: 'sim',
        filter: ['==', ['get', 'kind'], 'path'],
        paint: { 'line-color': '#7cc4ff', 'line-width': 2, 'line-dasharray': [2, 1] },
      })
      setReady(true)
    })
    return () => {
      map.remove()
      mapRef.current = null
    }
    // Created once; data and theme are applied below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    applyBasemap(map, 'satellite', theme === 'dark')
  }, [ready, theme])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('sim') as GeoJSONSource).setData((simulated ?? EMPTY) as unknown as SourceData)
    ;(map.getSource('scar') as GeoJSONSource).setData((scar ?? EMPTY) as unknown as SourceData)
    const b = simulated ? boundsOf(simulated) : null
    if (b) map.fitBounds(b, { padding: 30, duration: 0 })
  }, [ready, simulated, scar])

  return (
    <div className={className}>
      <div className="relative h-full overflow-hidden rounded-xl border border-line">
        <section ref={container} className="h-full w-full" aria-label="Simulated flood and observed flood scar" />
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-4 rounded-sm bg-[#ffb224]" aria-hidden /> Flood scar mapped from Sentinel-2 (before vs after)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-4 rounded-sm bg-[#3d8bfd]/50" aria-hidden /> Simulated inundation
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#7cc4ff]" aria-hidden /> Simulated flow path
        </span>
      </div>
    </div>
  )
}
