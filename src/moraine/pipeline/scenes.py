"""Stage: search each year's post-monsoon acquisitions, screen them for clear area, select the best."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pystac_client

from moraine.config import RegionConfig
from moraine.imagery import acquire
from moraine.imagery.sensors import SENSORS
from moraine.imagery.stac import (
    STAC_URL,
    Acquisition,
    load_acquisitions,
    save_acquisitions,
    search_acquisitions,
)
from moraine.log import get_logger
from moraine.terrain import cached_dem

log = get_logger(__name__)

SENTINEL2_FIRST_YEAR = 2016


def sensors_for_year(year: int) -> list[str]:
    return ["landsat", "sentinel2"] if year >= SENTINEL2_FIRST_YEAR else ["landsat"]


def scenes_path(region: RegionConfig, sensor: str, year: int) -> Path:
    return region.paths.scenes / f"{sensor}_{year}.json"


def interest_mask(region: RegionConfig) -> np.ndarray:
    """High terrain on the coarse screening grid: where glacial lakes can be."""
    coarse = region.mapping_grid(acquire.SCREEN_RESOLUTION)
    dem = cached_dem(region.paths, coarse)
    return np.nan_to_num(dem, nan=0.0) >= region.mapping.min_elevation_m


def run(
    region: RegionConfig,
    years: list[int] | None = None,
    sensors: list[str] | None = None,
    *,
    cutoff: date | None = None,
    force: bool = False,
) -> dict[tuple[str, int], list[Acquisition]]:
    client = pystac_client.Client.open(STAC_URL)
    interest = interest_mask(region)
    grid = region.mapping_grid(30.0)
    selected: dict[tuple[str, int], list[Acquisition]] = {}
    for year in years or region.years:
        for sensor_name in sensors_for_year(year):
            if sensors and sensor_name not in sensors:
                continue
            path = scenes_path(region, sensor_name, year)
            masks_path = path.with_suffix(".npz")
            if path.exists() and masks_path.exists() and not force:
                acqs = load_acquisitions(path)
                with np.load(masks_path) as npz:
                    masks = {k: npz[k] for k in npz.files}
            else:
                acqs = search_acquisitions(
                    SENSORS[sensor_name],
                    region.mapping_bbox,
                    region.season.interval(year),
                    region.scenes.max_scene_cloud,
                    client,
                )
                masks = acquire.screen_many(acqs, grid, interest)
                save_acquisitions(path, acqs)
                np.savez_compressed(masks_path, **masks)  # type: ignore[arg-type]  # numpy stubs type **kwds narrowly
            if cutoff is not None:
                acqs = [a for a in acqs if date.fromisoformat(a.date) <= cutoff]
            chosen = acquire.select(acqs, masks, region.scenes)
            selected[(sensor_name, year)] = chosen
            looks = np.sum([masks[a.id] for a in chosen], axis=0) if chosen else np.zeros(interest.shape)
            log.info(
                "%s %d: %d acquisitions, %d selected; clear looks per pixel median %.0f, %.0f%% of high terrain seen twice or more",
                sensor_name,
                year,
                len(acqs),
                len(chosen),
                float(np.median(looks[interest])) if interest.any() else 0.0,
                100.0 * float(np.mean(looks[interest] >= 2)) if interest.any() else 0.0,
            )
    return selected


def load_selection(
    region: RegionConfig, sensor: str, year: int, cutoff: date | None = None, since: date | None = None
) -> list[Acquisition]:
    """Re-derive the selection from saved screening results (no network). ``cutoff`` and
    ``since`` restrict the season to acquisitions on or before / on or after a date."""
    path = scenes_path(region, sensor, year)
    if not path.exists():
        return []
    acqs = load_acquisitions(path)
    with np.load(path.with_suffix(".npz")) as npz:
        masks = {k: npz[k] for k in npz.files}
    if cutoff is not None:
        acqs = [a for a in acqs if date.fromisoformat(a.date) <= cutoff]
    if since is not None:
        acqs = [a for a in acqs if date.fromisoformat(a.date) >= since]
    return acquire.select(acqs, masks, region.scenes)
