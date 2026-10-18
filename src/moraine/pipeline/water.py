"""Stage: classify water in every selected acquisition and aggregate a yearly water occurrence.

For each (sensor, year) the stage writes one GeoTIFF with three bands:

1. ``water``: number of valid looks classified as water
2. ``valid``: number of valid looks (clear, not snow, not in terrain shadow)
3. ``prob``: mean water probability over valid looks, scaled to 0-200

and one true-colour composite (mean surface reflectance x 10 000) used for time-lapse frames.
"""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

import numpy as np
from rasterio.errors import RasterioIOError

from moraine.config import RegionConfig
from moraine.grid import Grid
from moraine.imagery.acquire import read_observation
from moraine.imagery.io import read_raster, write_raster
from moraine.log import get_logger
from moraine.mapping.classifiers import GBMClassifier, RulesClassifier, WaterClassifier
from moraine.mapping.features import Terrain, scene_features
from moraine.paths import PROJECT_ROOT
from moraine.pipeline.scenes import load_selection, sensors_for_year
from moraine.terrain import cached_dem, high_terrain_windows, slope_aspect

log = get_logger(__name__)

RESOLUTION = 30.0
MODELS_DIR = PROJECT_ROOT / "models"
# Read margin below the lake elevation floor so lakes near the floor keep their full outline.
READ_MARGIN_M = 300.0


def mapping_terrain(region: RegionConfig, grid: Grid | None = None) -> Terrain:
    grid = grid or region.mapping_grid(RESOLUTION)
    dem = cached_dem(region.paths, grid)
    slope, aspect = slope_aspect(np.nan_to_num(dem, nan=float(np.nanmean(dem))), grid.resolution)
    return Terrain.build(dem, slope, aspect, grid.resolution)


def classifier_for(method: str, region: RegionConfig) -> WaterClassifier:
    if method == "rules":
        return RulesClassifier(region.mapping)
    if method == "gbm":
        return GBMClassifier.load(MODELS_DIR / "water_gbm.txt")
    raise ValueError(f"unknown method {method!r}")


def output_path(region: RegionConfig, method: str, sensor: str, year: int, tag: str = "") -> Path:
    directory = region.paths.water / (method + (f"@{tag}" if tag else ""))
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{sensor}_{year}.tif"


def rgb_path(region: RegionConfig, sensor: str, year: int, tag: str = "") -> Path:
    return region.paths.thumbs / f"rgb_{sensor}_{year}{'@' + tag if tag else ''}.tif"


def run(
    region: RegionConfig,
    years: list[int],
    *,
    method: str = "rules",
    force: bool = False,
    cutoff: date | None = None,
    since: date | None = None,
    tag: str = "",
) -> None:
    grid = region.mapping_grid(RESOLUTION)
    terrain = mapping_terrain(region, grid)
    windows = high_terrain_windows(np.nan_to_num(terrain.dem), region.mapping.min_elevation_m - READ_MARGIN_M)
    classifier = classifier_for(method, region)
    threshold = getattr(classifier, "threshold", 0.5)
    log.info(
        "Water classification (%s): %s",
        method,
        "full-grid reads" if windows is None else f"{len(windows)} high-terrain strips",
    )

    for year in years:
        for sensor in sensors_for_year(year):
            out = output_path(region, method, sensor, year, tag)
            if out.exists() and not force:
                continue
            acquisitions = load_selection(region, sensor, year, cutoff, since)
            if not acquisitions:
                log.warning("%s %d: no selected acquisitions", sensor, year)
                continue
            started = time.time()
            water = np.zeros(grid.shape, dtype=np.uint8)
            valid = np.zeros(grid.shape, dtype=np.uint8)
            prob_sum = np.zeros(grid.shape, dtype=np.float32)
            rgb_sum = np.zeros((3, *grid.shape), dtype=np.float32)
            rgb_n = np.zeros(grid.shape, dtype=np.uint8)
            used = 0
            for acq in acquisitions:
                try:
                    obs = read_observation(acq, grid, windows)
                except RasterioIOError as exc:
                    log.warning("Skipping %s: unreadable (%s)", acq.id, str(exc)[:100])
                    continue
                used += 1
                feats = scene_features(obs, terrain, region.mapping.shadow_buffer_px)
                prob = classifier.probability(feats)
                ok = ~np.isnan(prob)
                valid += ok
                water += ok & (prob >= threshold)
                prob_sum += np.where(ok, prob, 0.0)
                # Snow is part of the scene; only cloud, shadow and gaps are left out of the picture.
                clear = ~obs.unusable | obs.snow
                for i, band in enumerate(("red", "green", "blue")):
                    rgb_sum[i] += np.where(clear, obs.bands[band], 0.0)
                rgb_n += clear
                del obs, feats, prob
            mean_prob = np.where(valid > 0, prob_sum / np.maximum(valid, 1), 0.0)
            stack = np.stack([water, valid, np.round(mean_prob * 200).astype(np.uint8)])
            write_raster(out, stack, grid)
            rgb = np.where(rgb_n > 0, rgb_sum / np.maximum(rgb_n, 1), 0.0)
            write_raster(
                rgb_path(region, sensor, year, tag),
                np.clip(rgb * 10000, 0, 65535).astype(np.uint16),
                grid,
                nodata=0,
            )
            log.info(
                "%s %d: %d of %d acquisitions used, %.0f%% of high terrain seen twice, %.1f s",
                sensor,
                year,
                used,
                len(acquisitions),
                100 * float(np.mean(valid[terrain.dem >= region.mapping.min_elevation_m] >= 2)),
                time.time() - started,
            )


def composites(
    region: RegionConfig,
    years: list[int],
    *,
    tag: str = "",
    cutoff: date | None = None,
    since: date | None = None,
) -> None:
    """Rebuild only the true-colour composites (no classification), from cached imagery."""
    grid = region.mapping_grid(RESOLUTION)
    for year in years:
        for sensor in sensors_for_year(year):
            acquisitions = load_selection(region, sensor, year, cutoff, since)
            if not acquisitions:
                continue
            rgb_sum = np.zeros((3, *grid.shape), dtype=np.float32)
            rgb_n = np.zeros(grid.shape, dtype=np.uint8)
            for acq in acquisitions:
                try:
                    obs = read_observation(acq, grid, None)
                except RasterioIOError as exc:
                    log.warning("Skipping %s: unreadable (%s)", acq.id, str(exc)[:100])
                    continue
                clear = ~obs.unusable | obs.snow
                for i, band in enumerate(("red", "green", "blue")):
                    rgb_sum[i] += np.where(clear, obs.bands[band], 0.0)
                rgb_n += clear
            rgb = np.where(rgb_n > 0, rgb_sum / np.maximum(rgb_n, 1), 0.0)
            write_raster(
                rgb_path(region, sensor, year, tag),
                np.clip(rgb * 10000, 0, 65535).astype(np.uint16),
                grid,
                nodata=0,
            )
            log.info("Composite %s %d from %d acquisitions", sensor, year, len(acquisitions))


def load_year(
    region: RegionConfig, method: str, year: int, sensors: list[str] | None = None, tag: str = ""
) -> tuple[np.ndarray, np.ndarray, np.ndarray, Grid]:
    """Water looks, valid looks and mean probability for a year, summed over sensors.

    A tagged variant (e.g. the replay's pre-event cutoff) only re-runs some years; for a year it
    has no outputs for, the main outputs are used. The choice is made per year, never per
    sensor, so a tagged year can never mix in untagged (post-cutoff) scenes.
    """
    water = valid = prob_weighted = None
    grid = None
    sensor_list = sensors or sensors_for_year(year)
    if tag and not any(output_path(region, method, s, year, tag).exists() for s in sensor_list):
        tag = ""
    for sensor in sensor_list:
        path = output_path(region, method, sensor, year, tag)
        if not path.exists():
            continue
        stack, grid = read_raster(path)
        w, v, p = stack[0].astype(np.int16), stack[1].astype(np.int16), stack[2].astype(np.float32) / 200
        water = w if water is None else water + w
        valid = v if valid is None else valid + v
        prob_weighted = p * v if prob_weighted is None else prob_weighted + p * v
    if water is None or valid is None or prob_weighted is None or grid is None:
        raise FileNotFoundError(f"no water outputs for {year} ({method})")
    mean_prob = np.where(valid > 0, prob_weighted / np.maximum(valid, 1), 0.0).astype(np.float32)
    return water, valid, mean_prob, grid
