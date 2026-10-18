/** Number and unit formatting used across the app. Every function accepts null for "no data". */

const DASH = '–'

export function fmtNumber(value: number | null | undefined, digits = 0): string {
  if (value == null || !Number.isFinite(value)) return DASH
  return value.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** Areas: km² with precision that suits the size (0.012 km², 0.48 km², 1.62 km²). */
export function fmtArea(km2: number | null | undefined): string {
  if (km2 == null || !Number.isFinite(km2)) return DASH
  if (km2 === 0) return '0 km²'
  const digits = km2 < 0.1 ? 3 : 2
  return `${km2.toFixed(digits)} km²`
}

/** Area in hectares, the unit most glacial-lake reports use for small lakes. */
export function fmtHectares(km2: number | null | undefined): string {
  if (km2 == null || !Number.isFinite(km2)) return DASH
  return `${fmtNumber(km2 * 100, km2 * 100 < 10 ? 1 : 0)} ha`
}

export function fmtPercent(value: number | null | undefined, { signed = false, digits = 0 } = {}): string {
  if (value == null || !Number.isFinite(value)) return DASH
  const text = `${Math.abs(value).toFixed(digits)}%`
  if (!signed) return value < 0 ? `−${text}` : text
  if (value > 0) return `+${text}`
  if (value < 0) return `−${text}`
  return text
}

export function fmtSigned(value: number | null | undefined, digits = 2, unit = ''): string {
  if (value == null || !Number.isFinite(value)) return DASH
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${Math.abs(value).toFixed(digits)}${unit}`
}

export function fmtElevation(m: number | null | undefined): string {
  if (m == null || !Number.isFinite(m)) return DASH
  return `${fmtNumber(Math.round(m))} m`
}

export function fmtDistance(km: number | null | undefined): string {
  if (km == null || !Number.isFinite(km)) return DASH
  return km < 10 ? `${km.toFixed(1)} km` : `${Math.round(km)} km`
}

/** Minutes as "45 min" or "2 h 05 min". */
export function fmtDuration(minutes: number | null | undefined): string {
  if (minutes == null || !Number.isFinite(minutes)) return DASH
  if (minutes < 1) return '<1 min'
  if (minutes < 60) return `${Math.round(minutes)} min`
  const h = Math.floor(minutes / 60)
  const m = Math.round(minutes - h * 60)
  return `${h} h ${String(m).padStart(2, '0')} min`
}

export function fmtDischarge(m3s: number | null | undefined): string {
  if (m3s == null || !Number.isFinite(m3s)) return DASH
  if (m3s >= 1000) return `${fmtNumber(m3s / 1000, 1)}k m³/s`
  return `${fmtNumber(m3s)} m³/s`
}

export function fmtVolume(mcm: number | null | undefined): string {
  if (mcm == null || !Number.isFinite(mcm)) return DASH
  return `${fmtNumber(mcm, mcm < 1 ? 2 : 1)} million m³`
}

export function fmtCoord(lat: number, lon: number): string {
  return `${Math.abs(lat).toFixed(3)}°${lat >= 0 ? 'N' : 'S'} ${Math.abs(lon).toFixed(3)}°${lon >= 0 ? 'E' : 'W'}`
}

export function fmtDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Below this first area a percentage change mostly measures pixel noise; show km² instead. */
const SMALL_FIRST_AREA_KM2 = 0.05

/** Change since the first observation: a percentage for established lakes, absolute area for
 * lakes that started out tiny (a lake that grew from 3 pixels is not "+11 000%" in any useful
 * sense). */
export function fmtChange(lake: { area_km2: number; first_area_km2?: number | null; change_pct?: number | null }): string {
  const first = lake.first_area_km2
  if (first == null || lake.change_pct == null) return 'new'
  if (first < SMALL_FIRST_AREA_KM2) return `${fmtSigned(lake.area_km2 - first, 2)} km²`
  return fmtPercent(lake.change_pct, { signed: true })
}

/** Display name: the lake's name if it has one, otherwise its ID. */
export function lakeLabel(lake: { id: string; name?: string | null }): string {
  return lake.name ?? lake.id
}
