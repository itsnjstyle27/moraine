import maplibregl, { type ExpressionSpecification, type GeoJSONSource, type MapGeoJSONFeature } from 'maplibre-gl'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { LakeCollection } from '@/data/api'
import type { FeatureCollection, Point } from '@/data/geojson'
import type { LakeSummary } from '@/data/schema.gen'
import { fmtArea, fmtChange, fmtDuration, lakeLabel } from '@/lib/format'
import { TIER_HEX, tierMeta, type RiskTier } from '@/lib/risk'
import { useTheme } from '@/lib/theme'
import { applyBasemap, baseStyle, FONT, FONT_BOLD, type Basemap } from './style'

export interface MapPadding {
  top: number
  right: number
  bottom: number
  left: number
}

export interface LakeMapProps {
  lakes?: LakeCollection
  /** Lake IDs passing the watchlist filters; null shows every lake. */
  visibleIds: Set<string> | null
  selectedId?: string
  onSelect: (id: string) => void
  flood?: FeatureCollection | null
  bounds: [number, number, number, number]
  padding: MapPadding
  basemap: Basemap
  terrain3d: boolean
  /** Optional lake outline (e.g. a past year) drawn as a dashed overlay on the selected lake. */
  compareOutline?: FeatureCollection | null
  /** A point to fly to (e.g. a town in the flood's path); a new object triggers a new flight. */
  focus?: { lon: number; lat: number } | null
}

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

type SourceData = Parameters<GeoJSONSource['setData']>[0]

const TIER_COLOR: ExpressionSpecification = [
  'match',
  ['get', 'tier'],
  'very_high',
  TIER_HEX.very_high,
  'high',
  TIER_HEX.high,
  'moderate',
  TIER_HEX.moderate,
  'low',
  TIER_HEX.low,
  TIER_HEX.insufficient_data,
]

function lakePoints(lakes: LakeCollection | undefined): FeatureCollection<Point, LakeSummary> {
  if (!lakes) return { type: 'FeatureCollection', features: [] }
  // Highest risk last, so it draws on top where dots overlap.
  const sorted = [...lakes.features].sort((a, b) => b.properties.risk_rank - a.properties.risk_rank)
  return {
    type: 'FeatureCollection',
    features: sorted.map((f) => ({
      type: 'Feature',
      id: f.properties.id,
      geometry: { type: 'Point', coordinates: [f.properties.lon, f.properties.lat] },
      properties: f.properties,
    })),
  }
}

function popupContent(p: LakeSummary): HTMLElement {
  const root = document.createElement('div')
  root.className = 'moraine-popup'
  const title = document.createElement('div')
  title.className = 'moraine-popup-title'
  title.textContent = lakeLabel(p)
  const tier = document.createElement('div')
  tier.className = 'moraine-popup-tier'
  const swatch = document.createElement('span')
  swatch.style.background = TIER_HEX[p.tier as RiskTier]
  tier.append(swatch, document.createTextNode(`${tierMeta(p.tier).label} risk · rank ${p.risk_rank}`))
  const rows: [string, string][] = [
    ['Area', `${fmtArea(p.area_km2)} (${p.area_year})`],
    ['Change', p.first_year ? `${fmtChange(p)} since ${p.first_year}` : 'new lake'],
  ]
  if (p.first_arrival_min != null && p.nearest_settlement) {
    rows.push(['Flood reaches', `${p.nearest_settlement} in ${fmtDuration(p.first_arrival_min)}`])
  }
  const table = document.createElement('dl')
  for (const [k, v] of rows) {
    const dt = document.createElement('dt')
    dt.textContent = k
    const dd = document.createElement('dd')
    dd.textContent = v
    table.append(dt, dd)
  }
  root.append(title, tier, table)
  return root
}

export function LakeMap({
  lakes,
  visibleIds,
  selectedId,
  onSelect,
  flood,
  bounds,
  padding,
  basemap,
  terrain3d,
  compareOutline,
  focus,
}: LakeMapProps) {
  const container = useRef<HTMLElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const { theme } = useTheme()
  const dark = theme === 'dark'
  const onSelectRef = useRef(onSelect)
  onSelectRef.current = onSelect
  const points = useMemo(() => lakePoints(lakes), [lakes])

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const map = new maplibregl.Map({
      container: container.current,
      style: baseStyle(basemap, dark),
      bounds,
      fitBoundsOptions: { padding: 40 },
      maxPitch: 75,
      attributionControl: { compact: true },
      cooperativeGestures: false,
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right')
    map.addControl(new maplibregl.ScaleControl({ unit: 'metric', maxWidth: 120 }), 'bottom-right')

    map.on('load', () => {
      map.addSource('lakes', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      map.addSource('lake-points', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      map.addSource('flood', { type: 'geojson', data: EMPTY })
      map.addSource('compare', { type: 'geojson', data: EMPTY })

      map.addLayer({
        id: 'flood-fill',
        type: 'fill',
        source: 'flood',
        filter: ['==', ['get', 'kind'], 'inundation'],
        paint: { 'fill-color': '#3d8bfd', 'fill-opacity': 0.38 },
      })
      map.addLayer({
        id: 'flood-path-casing',
        type: 'line',
        source: 'flood',
        filter: ['==', ['get', 'kind'], 'path'],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#06121f', 'line-width': 5, 'line-opacity': 0.55 },
      })
      map.addLayer({
        id: 'flood-path',
        type: 'line',
        source: 'flood',
        filter: ['==', ['get', 'kind'], 'path'],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#7cc4ff', 'line-width': 2.5 },
      })
      map.addLayer({
        id: 'lake-fill',
        type: 'fill',
        source: 'lakes',
        paint: {
          'fill-color': TIER_COLOR,
          'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.7, 0.5],
        },
      })
      map.addLayer({
        id: 'lake-casing',
        type: 'line',
        source: 'lakes',
        paint: { 'line-color': '#000000', 'line-opacity': 0.45, 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 1.5, 14, 3.5] },
      })
      map.addLayer({
        id: 'lake-line',
        type: 'line',
        source: 'lakes',
        paint: { 'line-color': TIER_COLOR, 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 0.8, 14, 2] },
      })
      map.addLayer({
        id: 'compare-line',
        type: 'line',
        source: 'compare',
        paint: { 'line-color': '#ffffff', 'line-width': 1.6, 'line-dasharray': [2, 1.5] },
      })
      map.addLayer({
        id: 'lake-selected',
        type: 'line',
        source: 'lakes',
        filter: ['==', ['get', 'id'], ''],
        paint: { 'line-color': '#ffffff', 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 2, 14, 3.5] },
      })
      map.addLayer({
        id: 'lake-dot',
        type: 'circle',
        source: 'lake-points',
        maxzoom: 12.5,
        paint: {
          'circle-color': TIER_COLOR,
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            7,
            ['+', 2.5, ['*', 5, ['sqrt', ['get', 'area_km2']]]],
            11,
            ['+', 4, ['*', 9, ['sqrt', ['get', 'area_km2']]]],
          ],
          'circle-stroke-color': ['case', ['==', ['get', 'id'], ''], '#ffffff', 'rgba(6,18,31,0.85)'],
          'circle-stroke-width': ['case', ['boolean', ['feature-state', 'hover'], false], 2.5, 1.2],
          'circle-opacity': ['interpolate', ['linear'], ['zoom'], 10.5, 1, 12.5, 0],
          'circle-stroke-opacity': ['interpolate', ['linear'], ['zoom'], 10.5, 1, 12.5, 0],
        },
      })
      map.addLayer({
        id: 'lake-label',
        type: 'symbol',
        source: 'lake-points',
        minzoom: 9.5,
        filter: ['any', ['has', 'name'], ['<=', ['get', 'risk_rank'], 10]],
        layout: {
          'text-field': ['coalesce', ['get', 'name'], ['get', 'id']],
          'text-font': FONT_BOLD,
          'text-size': 11.5,
          'text-offset': [0, 1.1],
          'text-anchor': 'top',
          'text-optional': true,
        },
        paint: { 'text-color': '#ffffff', 'text-halo-color': 'rgba(6,18,31,0.9)', 'text-halo-width': 1.4 },
      })
      map.addLayer({
        id: 'flood-arrivals',
        type: 'circle',
        source: 'flood',
        filter: ['==', ['get', 'kind'], 'arrival'],
        paint: { 'circle-radius': 5, 'circle-color': '#ffffff', 'circle-stroke-color': '#06121f', 'circle-stroke-width': 2 },
      })
      map.addLayer({
        id: 'flood-arrival-labels',
        type: 'symbol',
        source: 'flood',
        filter: ['==', ['get', 'kind'], 'arrival'],
        layout: {
          'text-field': ['concat', ['get', 'name'], '\n', ['get', 'eta']],
          'text-font': FONT,
          'text-size': 11,
          'text-offset': [0.9, 0],
          'text-anchor': 'left',
          'text-justify': 'left',
          'text-optional': true,
        },
        paint: { 'text-color': '#ffffff', 'text-halo-color': 'rgba(6,18,31,0.92)', 'text-halo-width': 1.5 },
      })
      setReady(true)
    })

    // Hover and click on lakes (polygons when zoomed in, dots when zoomed out).
    const popup = new maplibregl.Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 12,
      maxWidth: '280px',
      className: 'moraine-popup-wrap',
    })
    let hovered: string | null = null
    const setHover = (id: string | null) => {
      for (const source of ['lakes', 'lake-points']) {
        if (hovered) map.setFeatureState({ source, id: hovered }, { hover: false })
        if (id) map.setFeatureState({ source, id }, { hover: true })
      }
      hovered = id
    }
    const onMove = (event: maplibregl.MapMouseEvent & { features?: MapGeoJSONFeature[] }) => {
      const feature = event.features?.[0]
      if (!feature) return
      const props = feature.properties as unknown as LakeSummary
      map.getCanvas().style.cursor = 'pointer'
      setHover(props.id)
      popup.setLngLat(event.lngLat).setDOMContent(popupContent(props)).addTo(map)
    }
    const onLeave = () => {
      map.getCanvas().style.cursor = ''
      setHover(null)
      popup.remove()
    }
    const onClick = (event: maplibregl.MapMouseEvent & { features?: MapGeoJSONFeature[] }) => {
      const id = event.features?.[0]?.properties?.id
      if (typeof id === 'string') onSelectRef.current(id)
    }
    for (const layer of ['lake-fill', 'lake-dot']) {
      map.on('mousemove', layer, onMove)
      map.on('mouseleave', layer, onLeave)
      map.on('click', layer, onClick)
    }

    return () => {
      popup.remove()
      map.remove()
      mapRef.current = null
      setReady(false)
    }
    // The map is created once; later prop changes are applied by the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Data.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready || !lakes) return
    ;(map.getSource('lakes') as GeoJSONSource).setData(lakes as unknown as SourceData)
    ;(map.getSource('lake-points') as GeoJSONSource).setData(points as unknown as SourceData)
  }, [ready, lakes, points])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('flood') as GeoJSONSource).setData((flood ?? EMPTY) as unknown as SourceData)
  }, [ready, flood])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('compare') as GeoJSONSource).setData((compareOutline ?? EMPTY) as unknown as SourceData)
  }, [ready, compareOutline])

  // Filters.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    const visible: ExpressionSpecification | true = visibleIds ? ['in', ['get', 'id'], ['literal', [...visibleIds]]] : true
    for (const layer of ['lake-fill', 'lake-casing', 'lake-line', 'lake-dot']) {
      map.setFilter(layer, visible === true ? null : visible)
    }
    const labelFilter: ExpressionSpecification = ['any', ['has', 'name'], ['<=', ['get', 'risk_rank'], 10]]
    map.setFilter('lake-label', visible === true ? labelFilter : ['all', labelFilter, visible])
  }, [ready, visibleIds])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    map.setFilter('lake-selected', ['==', ['get', 'id'], selectedId ?? ''])
    map.setPaintProperty('lake-dot', 'circle-stroke-color', [
      'case',
      ['==', ['get', 'id'], selectedId ?? ''],
      '#ffffff',
      'rgba(6,18,31,0.85)',
    ])
  }, [ready, selectedId])

  // Basemap, theme and terrain.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    applyBasemap(map, basemap, dark)
  }, [ready, basemap, dark])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    if (terrain3d) {
      map.setTerrain({ source: 'dem', exaggeration: 1.35 })
      if (map.getPitch() < 30) map.easeTo({ pitch: 58, duration: 900 })
    } else {
      map.setTerrain(null)
      if (map.getPitch() > 0) map.easeTo({ pitch: 0, bearing: 0, duration: 700 })
    }
  }, [ready, terrain3d])

  // Fly to the selected lake, leaving room for the panels.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready || !selectedId || !lakes) return
    const feature = lakes.features.find((f) => f.properties.id === selectedId)
    if (!feature) return
    const coords = (feature.geometry.type === 'Polygon' ? feature.geometry.coordinates : feature.geometry.coordinates.flat()).flat()
    let [w, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity]
    for (const [x, y] of coords as [number, number][]) {
      w = Math.min(w, x)
      e = Math.max(e, x)
      s = Math.min(s, y)
      n = Math.max(n, y)
    }
    // Keep some valley context around small lakes.
    const pad = 0.012
    map.fitBounds(
      [
        [w - pad, s - pad],
        [e + pad, n + pad],
      ],
      { padding, maxZoom: 14, duration: 1400, pitch: terrain3d ? 55 : 0, essential: true },
    )
    // Padding is applied when the selection changes, not on every resize.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, selectedId, lakes])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready || !focus) return
    map.flyTo({ center: [focus.lon, focus.lat], zoom: Math.max(map.getZoom(), 12.5), duration: 1200, essential: true })
  }, [ready, focus])

  // MapLibre's own CSS sets position: relative on the map element, so the element fills a
  // positioned wrapper instead of being absolutely positioned itself.
  return (
    <div className="absolute inset-0">
      <section ref={container} className="h-full w-full" aria-label="Map of glacial lakes" />
    </div>
  )
}
