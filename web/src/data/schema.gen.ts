/* Generated from the pipeline's pydantic models by 'npm run gen:types'. Do not edit. */

export interface MoraineData {
  Manifest?: Manifest;
  LakeSummary?: LakeSummary;
  LakeDetail?: LakeDetail;
  ChangesFeed?: ChangesFeed;
  Replay?: Replay;
  Validation?: Validation;
}
export interface Manifest {
  schema_version?: 1;
  generated_at: string;
  pipeline_version: string;
  config_hash: string;
  region: RegionInfo;
  stats: HeadlineStats;
  tiers: TierCount[];
  has_replay: boolean;
  has_changes: boolean;
  attributions: Attribution[];
}
export interface RegionInfo {
  name: string;
  title: string;
  mapping_bbox: BBox;
  flood_bbox: BBox;
  first_year: number;
  last_year: number;
  /**
   * Seasonal window used every year, e.g. '1 Sep - 15 Nov'
   */
  season: string;
}
export interface BBox {
  west: number;
  south: number;
  east: number;
  north: number;
}
export interface HeadlineStats {
  lakes: number;
  /**
   * Lakes with a significant positive area trend
   */
  lakes_growing: number;
  /**
   * Lakes with a significant negative area trend
   */
  lakes_shrinking: number;
  /**
   * Total area of all lakes in their latest well-observed year
   */
  total_area_km2: number;
  /**
   * Change in total area between the early and recent epochs, over lakes observed in both
   */
  epoch_change_pct: number | null;
  /**
   * @minItems 2
   * @maxItems 2
   */
  early_epoch: [number, number];
  /**
   * @minItems 2
   * @maxItems 2
   */
  recent_epoch: [number, number];
  /**
   * Lakes absent in the early epoch and present in the recent one
   */
  new_lakes: number;
  acquisitions: number;
  years_observed: number;
}
export interface TierCount {
  tier: "very_high" | "high" | "moderate" | "low" | "insufficient_data";
  lakes: number;
}
export interface Attribution {
  name: string;
  role: string;
  citation: string;
  licence: string;
  url: string;
}
/**
 * Properties of a lake in ``lakes.geojson`` and the head of its detail file.
 */
export interface LakeSummary {
  /**
   * GLIMS-style ID from the centroid, e.g. G088194E27912N
   */
  id: string;
  name?: string | null;
  lon: number;
  lat: number;
  elevation_m: number;
  /**
   * Area in the most recent well-observed year
   */
  area_km2: number;
  area_year: number;
  first_area_km2: number | null;
  first_year: number | null;
  /**
   * Relative change from the first to the latest well-observed year
   */
  change_pct: number | null;
  trend_km2_per_decade: number | null;
  trend_significant: boolean;
  risk_rank: number;
  risk_score: number;
  hazard_score: number;
  exposure_score: number;
  tier: "very_high" | "high" | "moderate" | "low" | "insufficient_data";
  glacier_contact: boolean;
  /**
   * Estimated volume in million cubic metres (central estimate)
   */
  volume_mcm: number;
  buildings_exposed: number | null;
  nearest_settlement: string | null;
  /**
   * Simulated flood arrival at the first exposed settlement
   */
  first_arrival_min: number | null;
}
export interface LakeDetail {
  summary: LakeSummary;
  series: SeriesPoint[];
  trend: Trend | null;
  hazard: HazardFactor[];
  flood: FloodScenario | null;
  frames: Frame[];
  /**
   * Width / height of the time-lapse frames
   */
  frame_aspect: number;
  /**
   * GeoJSON FeatureCollection of yearly outlines
   */
  outlines_url: string;
  notes: string[];
}
export interface SeriesPoint {
  year: number;
  /**
   * None when the lake was not observed well enough that year
   */
  area_km2: number | null;
  area_err_km2: number | null;
  observed_share: number;
  /**
   * Mean clear looks over the lake that year
   */
  looks: number;
  sensors: ("landsat" | "sentinel2")[];
  quality: "good" | "partial" | "missing";
}
export interface Trend {
  slope_km2_per_year: number;
  /**
   * @minItems 2
   * @maxItems 2
   */
  slope_ci: [number, number];
  p_value: number;
  significant: boolean;
  change_point_year: number | null;
  /**
   * km2/yr before the change point
   */
  rate_before: number | null;
  /**
   * km2/yr after the change point
   */
  rate_after: number | null;
  /**
   * Years with a sudden loss of area (possible outburst or drainage)
   */
  drainage_years: number[];
}
export interface HazardFactor {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  /**
   * Factor score, 0 = benign, 1 = most hazardous
   */
  score: number;
  weight: number;
  /**
   * weight x score, the factor's share of the hazard score
   */
  contribution: number;
  /**
   * Percentile among the region's lakes
   */
  percentile: number;
  explanation: string;
}
export interface FloodScenario {
  /**
   * Low, central and high lake volume estimates
   *
   * @minItems 3
   * @maxItems 3
   */
  volume_mcm: [number, number, number];
  released_mcm: number;
  /**
   * Low, central and high peak discharge at the breach
   *
   * @minItems 3
   * @maxItems 3
   */
  peak_discharge_m3s: [number, number, number];
  path_length_km: number;
  /**
   * Distance at which the simulated peak falls below damaging levels
   */
  reach_km: number;
  arrivals: ArrivalPoint[];
  buildings_exposed: number;
  roads_km_exposed: number;
  bridges_exposed: number;
  hydropower_exposed: number;
  /**
   * GeoJSON with the flow path and inundation polygons
   */
  geometry_url: string;
}
export interface ArrivalPoint {
  name: string;
  kind: "town" | "village" | "dam" | "bridge" | "hydropower" | "road";
  distance_km: number;
  arrival_min: number;
  peak_discharge_m3s: number;
  flow_depth_m: number | null;
  lon: number;
  lat: number;
}
export interface Frame {
  year: number;
  sensor: "landsat" | "sentinel2";
  url: string;
  area_km2: number | null;
  quality: "good" | "partial" | "missing";
  /**
   * SVG path of the lake outline that year, in the frame's 0-1000 viewBox
   */
  outline_path: string | null;
  /**
   * Display label when the year alone is ambiguous (e.g. after an event)
   */
  label?: string | null;
}
export interface ChangesFeed {
  generated_at: string;
  latest_year: number;
  events: ChangeEvent[];
}
export interface ChangeEvent {
  lake_id: string;
  lake_name: string | null;
  kind: "new_lake" | "rapid_growth" | "drainage" | "accelerating";
  year: number;
  magnitude: number;
  unit: string;
  description: string;
  tier: "very_high" | "high" | "moderate" | "low" | "insufficient_data";
}
export interface Replay {
  lake_id: string;
  lake_name: string;
  event_date: string;
  cutoff_date: string;
  pre_event_rank: number;
  lakes_ranked: number;
  pre_event_tier: "very_high" | "high" | "moderate" | "low" | "insufficient_data";
  top: ReplayRankEntry[];
  area_before_km2: number | null;
  area_after_km2: number | null;
  released_mcm_estimate: number | null;
  comparisons: ReplayComparison[];
  simulated_geometry_url: string;
  observed_scar_url: string | null;
  frames: Frame[];
  frame_aspect: number;
  findings: string[];
}
export interface ReplayRankEntry {
  lake_id: string;
  name?: string | null;
  rank: number;
  risk_score: number;
  tier: "very_high" | "high" | "moderate" | "low" | "insufficient_data";
  area_km2: number;
}
export interface ReplayComparison {
  metric: string;
  simulated: number | null;
  observed: number | null;
  unit: string;
  note: string;
}
export interface Validation {
  generated_at: string;
  sections: ValidationSection[];
}
export interface ValidationSection {
  key: string;
  title: string;
  summary: string;
  rows: MetricRow[];
}
export interface MetricRow {
  label: string;
  value: number | null;
  unit?: string;
  detail?: string;
}
