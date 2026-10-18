"""The data contract between the pipeline and the web app.

Everything the app reads is one of these models, serialised to JSON under ``web/public/data``.
``moraine export --schema`` writes their JSON Schema, from which ``npm run gen:types``
generates the TypeScript types, so the two sides cannot drift apart silently.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskTier = Literal["very_high", "high", "moderate", "low", "insufficient_data"]
Sensor = Literal["landsat", "sentinel2"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- shared ---------------------------------------------------------------------------------


class BBox(_Model):
    west: float
    south: float
    east: float
    north: float


class Attribution(_Model):
    name: str
    role: str
    citation: str
    licence: str
    url: str


# -- manifest -------------------------------------------------------------------------------


class RegionInfo(_Model):
    name: str
    title: str
    mapping_bbox: BBox
    flood_bbox: BBox
    first_year: int
    last_year: int
    season: str = Field(description="Seasonal window used every year, e.g. '1 Sep - 15 Nov'")


class TierCount(_Model):
    tier: RiskTier
    lakes: int


class HeadlineStats(_Model):
    lakes: int
    lakes_growing: int = Field(description="Lakes with a significant positive area trend")
    lakes_shrinking: int = Field(description="Lakes with a significant negative area trend")
    total_area_km2: float = Field(description="Total area of all lakes in their latest well-observed year")
    epoch_change_pct: float | None = Field(
        description="Change in total area between the early and recent epochs, over lakes observed in both"
    )
    early_epoch: tuple[int, int]
    recent_epoch: tuple[int, int]
    new_lakes: int = Field(description="Lakes absent in the early epoch and present in the recent one")
    acquisitions: int
    years_observed: int


class Manifest(_Model):
    schema_version: Literal[1] = 1
    generated_at: datetime
    pipeline_version: str
    config_hash: str
    region: RegionInfo
    stats: HeadlineStats
    tiers: list[TierCount]
    has_replay: bool
    has_changes: bool
    attributions: list[Attribution]


# -- lakes ----------------------------------------------------------------------------------


class LakeSummary(_Model):
    """Properties of a lake in ``lakes.geojson`` and the head of its detail file."""

    id: str = Field(description="GLIMS-style ID from the centroid, e.g. G088194E27912N")
    name: str | None = None
    lon: float
    lat: float
    elevation_m: float
    area_km2: float = Field(description="Area in the most recent well-observed year")
    area_year: int
    first_area_km2: float | None
    first_year: int | None
    change_pct: float | None = Field(
        description="Relative change from the first to the latest well-observed year"
    )
    trend_km2_per_decade: float | None
    trend_significant: bool
    risk_rank: int
    risk_score: float = Field(ge=0, le=1)
    hazard_score: float = Field(ge=0, le=1)
    exposure_score: float = Field(ge=0, le=1)
    tier: RiskTier
    glacier_contact: bool
    volume_mcm: float = Field(description="Estimated volume in million cubic metres (central estimate)")
    buildings_exposed: int | None
    nearest_settlement: str | None
    first_arrival_min: float | None = Field(
        description="Simulated flood arrival at the first exposed settlement"
    )


class SeriesPoint(_Model):
    year: int
    area_km2: float | None = Field(description="None when the lake was not observed well enough that year")
    area_err_km2: float | None
    observed_share: float = Field(ge=0, le=1)
    looks: float = Field(description="Mean clear looks over the lake that year")
    sensors: list[Sensor]
    quality: Literal["good", "partial", "missing"]


class Trend(_Model):
    slope_km2_per_year: float
    slope_ci: tuple[float, float]
    p_value: float
    significant: bool
    change_point_year: int | None
    rate_before: float | None = Field(description="km2/yr before the change point")
    rate_after: float | None = Field(description="km2/yr after the change point")
    drainage_years: list[int] = Field(
        description="Years with a sudden loss of area (possible outburst or drainage)"
    )


class HazardFactor(_Model):
    key: str
    label: str
    value: float | None
    unit: str
    score: float = Field(ge=0, le=1, description="Factor score, 0 = benign, 1 = most hazardous")
    weight: float
    contribution: float = Field(description="weight x score, the factor's share of the hazard score")
    percentile: float = Field(ge=0, le=100, description="Percentile among the region's lakes")
    explanation: str


class ArrivalPoint(_Model):
    name: str
    kind: Literal["town", "village", "dam", "bridge", "hydropower", "road"]
    distance_km: float
    arrival_min: float
    peak_discharge_m3s: float
    flow_depth_m: float | None
    lon: float
    lat: float


class FloodScenario(_Model):
    volume_mcm: tuple[float, float, float] = Field(description="Low, central and high lake volume estimates")
    released_mcm: float
    peak_discharge_m3s: tuple[float, float, float] = Field(
        description="Low, central and high peak discharge at the breach"
    )
    path_length_km: float
    reach_km: float = Field(description="Distance at which the simulated peak falls below damaging levels")
    arrivals: list[ArrivalPoint]
    buildings_exposed: int
    roads_km_exposed: float
    bridges_exposed: int
    hydropower_exposed: int
    geometry_url: str = Field(description="GeoJSON with the flow path and inundation polygons")


class Frame(_Model):
    year: int
    sensor: Sensor
    url: str
    area_km2: float | None
    quality: Literal["good", "partial", "missing"]
    outline_path: str | None = Field(
        description="SVG path of the lake outline that year, in the frame's 0-1000 viewBox"
    )
    label: str | None = Field(
        None, description="Display label when the year alone is ambiguous (e.g. after an event)"
    )


class LakeDetail(_Model):
    summary: LakeSummary
    series: list[SeriesPoint]
    trend: Trend | None
    hazard: list[HazardFactor]
    flood: FloodScenario | None
    frames: list[Frame]
    frame_aspect: float = Field(description="Width / height of the time-lapse frames")
    outlines_url: str = Field(description="GeoJSON FeatureCollection of yearly outlines")
    notes: list[str]


# -- changes, replay, validation ------------------------------------------------------------


class ChangeEvent(_Model):
    lake_id: str
    lake_name: str | None
    kind: Literal["new_lake", "rapid_growth", "drainage", "accelerating"]
    year: int
    magnitude: float
    unit: str
    description: str
    tier: RiskTier


class ChangesFeed(_Model):
    generated_at: datetime
    latest_year: int
    events: list[ChangeEvent]


class ReplayRankEntry(_Model):
    lake_id: str
    name: str | None = None
    rank: int
    risk_score: float
    tier: RiskTier
    area_km2: float


class ReplayComparison(_Model):
    metric: str
    simulated: float | None
    observed: float | None
    unit: str
    note: str


class Replay(_Model):
    lake_id: str
    lake_name: str
    event_date: date
    cutoff_date: date
    pre_event_rank: int
    lakes_ranked: int
    pre_event_tier: RiskTier
    top: list[ReplayRankEntry]
    area_before_km2: float | None
    area_after_km2: float | None
    released_mcm_estimate: float | None
    comparisons: list[ReplayComparison]
    simulated_geometry_url: str
    observed_scar_url: str | None
    frames: list[Frame]
    frame_aspect: float
    findings: list[str]


class MetricRow(_Model):
    label: str
    value: float | None
    unit: str = ""
    detail: str = ""


class ValidationSection(_Model):
    key: str
    title: str
    summary: str
    rows: list[MetricRow]


class Validation(_Model):
    generated_at: datetime
    sections: list[ValidationSection]


EXPORTED_MODELS: dict[str, type[BaseModel]] = {
    "Manifest": Manifest,
    "LakeSummary": LakeSummary,
    "LakeDetail": LakeDetail,
    "ChangesFeed": ChangesFeed,
    "Replay": Replay,
    "Validation": Validation,
}
