import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import type { Feature, FeatureCollection, Geometry, Polygon, MultiPolygon } from './geojson'
import type { ChangesFeed, LakeDetail, LakeSummary, Manifest, Replay, Validation } from './schema.gen'

/** Base URL of the exported data, respecting Vite's base path (e.g. GitHub Pages sub-path). */
export const DATA_URL = `${import.meta.env.BASE_URL}data/`

export class DataError extends Error {
  readonly status: number
  readonly url: string
  constructor(url: string, status: number) {
    super(status === 404 ? `Not found: ${url}` : `Request for ${url} failed (${status})`)
    this.status = status
    this.url = url
  }
}

export function dataUrl(path: string): string {
  return /^https?:/.test(path) ? path : `${DATA_URL}${path.replace(/^\//, '')}`
}

export async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = dataUrl(path)
  const response = await fetch(url, { signal })
  if (!response.ok) throw new DataError(url, response.status)
  return (await response.json()) as T
}

export type LakeFeature = Feature<Polygon | MultiPolygon, LakeSummary>
export type LakeCollection = FeatureCollection<Polygon | MultiPolygon, LakeSummary>

const STATIC = { staleTime: Infinity, gcTime: 30 * 60 * 1000 } as const

export function useManifest(): UseQueryResult<Manifest> {
  return useQuery({ queryKey: ['manifest'], queryFn: ({ signal }) => fetchJson<Manifest>('manifest.json', signal), ...STATIC })
}

export function useLakes(): UseQueryResult<LakeCollection> {
  return useQuery({ queryKey: ['lakes'], queryFn: ({ signal }) => fetchJson<LakeCollection>('lakes.geojson', signal), ...STATIC })
}

export function useLake(id: string | undefined): UseQueryResult<LakeDetail> {
  return useQuery({
    queryKey: ['lake', id],
    queryFn: ({ signal }) => fetchJson<LakeDetail>(`lakes/${id}.json`, signal),
    enabled: Boolean(id),
    ...STATIC,
  })
}

export function useGeoJson<G extends Geometry = Geometry, P = Record<string, unknown>>(
  path: string | null | undefined,
): UseQueryResult<FeatureCollection<G, P>> {
  return useQuery({
    queryKey: ['geojson', path],
    queryFn: ({ signal }) => fetchJson<FeatureCollection<G, P>>(path as string, signal),
    enabled: Boolean(path),
    ...STATIC,
  })
}

export function useChanges(): UseQueryResult<ChangesFeed> {
  return useQuery({ queryKey: ['changes'], queryFn: ({ signal }) => fetchJson<ChangesFeed>('changes.json', signal), ...STATIC })
}

export function useReplay(): UseQueryResult<Replay> {
  return useQuery({ queryKey: ['replay'], queryFn: ({ signal }) => fetchJson<Replay>('replay.json', signal), ...STATIC })
}

export function useValidation(): UseQueryResult<Validation> {
  return useQuery({ queryKey: ['validation'], queryFn: ({ signal }) => fetchJson<Validation>('validation.json', signal), ...STATIC })
}
