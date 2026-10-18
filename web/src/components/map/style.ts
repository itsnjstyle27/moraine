import type { Map as MlMap, StyleSpecification } from 'maplibre-gl'

/**
 * Base map style: three interchangeable raster basemaps (satellite, light map, dark map), a
 * hillshade, and a DEM for 3D terrain. All sources are free and need no API key.
 */

export type Basemap = 'satellite' | 'map'

const EOX_ATTRIBUTION =
  '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless 2024</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024)'
const CARTO_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors © <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>'
const DEM_ATTRIBUTION =
  'Terrain: <a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">AWS Terrain Tiles</a>'

const TERRARIUM = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'

export const GLYPHS = 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf'
export const FONT = ['Noto Sans Regular']
export const FONT_BOLD = ['Noto Sans Bold']

export function baseStyle(basemap: Basemap, dark: boolean): StyleSpecification {
  return {
    version: 8,
    glyphs: GLYPHS,
    sources: {
      imagery: {
        type: 'raster',
        tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg'],
        tileSize: 256,
        maxzoom: 15,
        attribution: EOX_ATTRIBUTION,
      },
      'carto-dark': {
        type: 'raster',
        tiles: ['a', 'b', 'c'].map((s) => `https://${s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png`),
        tileSize: 256,
        maxzoom: 18,
        attribution: CARTO_ATTRIBUTION,
      },
      'carto-light': {
        type: 'raster',
        tiles: ['a', 'b', 'c'].map((s) => `https://${s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png`),
        tileSize: 256,
        maxzoom: 18,
        attribution: CARTO_ATTRIBUTION,
      },
      dem: { type: 'raster-dem', tiles: [TERRARIUM], encoding: 'terrarium', tileSize: 256, maxzoom: 14, attribution: DEM_ATTRIBUTION },
      'dem-shade': { type: 'raster-dem', tiles: [TERRARIUM], encoding: 'terrarium', tileSize: 256, maxzoom: 13 },
    },
    layers: [
      { id: 'background', type: 'background', paint: { 'background-color': dark ? '#0a0f14' : '#e9edf1' } },
      {
        id: 'imagery',
        type: 'raster',
        source: 'imagery',
        layout: { visibility: basemap === 'satellite' ? 'visible' : 'none' },
        paint: { 'raster-saturation': -0.1, 'raster-contrast': 0.05 },
      },
      { id: 'carto-dark', type: 'raster', source: 'carto-dark', layout: { visibility: basemap === 'map' && dark ? 'visible' : 'none' } },
      { id: 'carto-light', type: 'raster', source: 'carto-light', layout: { visibility: basemap === 'map' && !dark ? 'visible' : 'none' } },
      {
        id: 'hillshade',
        type: 'hillshade',
        source: 'dem-shade',
        layout: { visibility: basemap === 'map' ? 'visible' : 'none' },
        paint: {
          'hillshade-exaggeration': 0.45,
          'hillshade-shadow-color': dark ? '#000000' : '#5b6b7c',
          'hillshade-highlight-color': dark ? '#3a4a5c' : '#ffffff',
          'hillshade-accent-color': dark ? '#0a0f14' : '#8795a5',
        },
      },
    ],
  }
}

export function applyBasemap(map: MlMap, basemap: Basemap, dark: boolean): void {
  const set = (id: string, visible: boolean) => {
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
  }
  set('imagery', basemap === 'satellite')
  set('carto-dark', basemap === 'map' && dark)
  set('carto-light', basemap === 'map' && !dark)
  set('hillshade', basemap === 'map')
  if (map.getLayer('background')) map.setPaintProperty('background', 'background-color', dark ? '#0a0f14' : '#e9edf1')
}
