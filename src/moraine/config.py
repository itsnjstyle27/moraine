"""Region configuration, loaded from ``configs/regions/<name>.yaml`` and validated."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from moraine.grid import Grid
from moraine.paths import CONFIG_DIR, RegionPaths

BBox = tuple[float, float, float, float]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Season(_Model):
    """Day-of-year window (MM-DD) used every year: ice-free lakes, monsoon clouds gone."""

    start: str = "09-01"
    end: str = "11-15"

    @field_validator("start", "end")
    @classmethod
    def _mmdd(cls, value: str) -> str:
        date.fromisoformat(f"2001-{value}")
        return value

    def interval(self, year: int) -> str:
        return f"{year}-{self.start}/{year}-{self.end}"


class SceneSettings(_Model):
    max_scene_cloud: float = Field(60.0, ge=0, le=100, description="Scene-level cloud cover cut-off (%)")
    min_clear_in_footprint: float = Field(
        0.3, ge=0, le=1, description="Clear share of the covered high terrain"
    )
    target_looks: int = Field(4, ge=1, description="Clear looks per pixel the greedy selection aims for")
    min_gain_fraction: float = Field(
        0.002, ge=0, description="Stop when the next acquisition adds less than this"
    )
    max_scenes_per_year: int = Field(10, ge=1)
    min_valid_observations: int = Field(
        2, ge=1, description="Clear looks a pixel needs before it can be mapped"
    )


class MappingSettings(_Model):
    min_elevation_m: float = 3000.0
    max_slope_deg: float = 20.0
    min_lake_area_m2: float = 9000.0
    water_vote_fraction: float = Field(0.5, gt=0, le=1)
    ndwi_threshold: float = 0.10
    mndwi_threshold: float = 0.20
    shadow_buffer_px: int = 1


class PointOfInterest(_Model):
    name: str
    lon: float
    lat: float
    kind: Literal["town", "dam", "bridge", "lake", "gauge"]


class ReplayReference(_Model):
    """Independent observations of the event that the replay is compared with."""

    area_before_km2: float | None = None
    area_after_km2: float | None = None
    area_source: str = ""
    travel_time_min: float | None = Field(None, description="Breach-to-dam travel time of the flood peak")
    travel_time_source: str = ""


class ReplaySettings(_Model):
    lake_name: str
    lake_lon: float
    lake_lat: float
    event_date: date
    cutoff_date: date
    reference: ReplayReference = ReplayReference()

    @model_validator(mode="after")
    def _cutoff_before_event(self) -> ReplaySettings:
        if self.cutoff_date >= self.event_date:
            raise ValueError("cutoff_date must be before event_date")
        return self


class RegionConfig(_Model):
    name: str
    title: str
    crs: str
    mapping_bbox: BBox = Field(description="WGS84 bbox (W, S, E, N) searched for glacial lakes")
    flood_bbox: BBox = Field(description="WGS84 bbox (W, S, E, N) for flood routing and exposure")
    first_year: int = 1988
    last_year: int = 2025
    season: Season = Season()
    scenes: SceneSettings = SceneSettings()
    mapping: MappingSettings = MappingSettings()
    replay: ReplaySettings | None = None
    points: list[PointOfInterest] = []

    @model_validator(mode="after")
    def _check(self) -> RegionConfig:
        for bbox in (self.mapping_bbox, self.flood_bbox):
            w, s, e, n = bbox
            if not (w < e and s < n):
                raise ValueError(f"invalid bbox {bbox}")
        if self.first_year > self.last_year:
            raise ValueError("first_year must not be after last_year")
        return self

    @property
    def years(self) -> list[int]:
        return list(range(self.first_year, self.last_year + 1))

    @cached_property
    def paths(self) -> RegionPaths:
        return RegionPaths.for_region(self.name)

    def mapping_grid(self, resolution: float) -> Grid:
        return Grid.from_lonlat_bbox(self.mapping_bbox, self.crs, resolution)

    def flood_grid(self, resolution: float = 30.0) -> Grid:
        return Grid.from_lonlat_bbox(self.flood_bbox, self.crs, resolution)

    def config_hash(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()[:12]


def load_region(name_or_path: str | Path) -> RegionConfig:
    path = Path(name_or_path)
    if not path.suffix:
        path = CONFIG_DIR / "regions" / f"{name_or_path}.yaml"
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return RegionConfig.model_validate(data)
