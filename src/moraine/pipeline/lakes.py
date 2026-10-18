"""Stage: yearly lake masks -> lake polygons with stable IDs.

A pixel is lake in a year when it was seen clearly at least ``min_valid_observations`` times
and classified as water in at least ``water_vote_fraction`` of those looks. Connected lake
pixels form a lake; small, steep, low-lying or river-like components are dropped.

Lake identity: a pixel that was lake in at least ``MIN_LAKE_YEARS`` years is *persistent*.
Connected persistent pixels (lightly dilated, so a lake that grows into its neighbour keeps one
identity) form a lake's *footprint*, and every yearly outline is clipped to its footprint, which
removes one-off detections. Footprints get GLIMS-style IDs from their centroid, e.g.
``G088194E27912N``.

Observation quality of a lake-year is the share of its shoreline ring (pixels just outside the
detected lake) that was seen clearly; in years with no lake detected, the share of the lake's
usual core that was seen.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
from rasterio.windows import Window
from scipy import ndimage
from shapely.geometry import shape
from shapely.ops import unary_union

from moraine.config import RegionConfig
from moraine.grid import Grid
from moraine.imagery.io import read_raster, write_raster
from moraine.log import get_logger
from moraine.pipeline import water as water_stage
from moraine.pipeline.water import mapping_terrain
from moraine.terrain import cached_ice

log = get_logger(__name__)

EIGHT = np.ones((3, 3), dtype=bool)
# Lakes in valleys can be long, but a component this elongated is a river reach.
MAX_ELONGATION = 12.0
MIN_LAKE_YEARS = 2


@dataclass(frozen=True)
class YearMask:
    year: int
    lake: np.ndarray  # bool
    observed: np.ndarray  # bool: enough valid looks to decide
    probability: np.ndarray  # float32 mean water probability
    looks: np.ndarray  # int: valid looks


def year_mask(region: RegionConfig, method: str, year: int, tag: str = "") -> tuple[YearMask, Grid]:
    water, valid, prob, grid = water_stage.load_year(region, method, year, tag=tag)
    observed = valid >= region.scenes.min_valid_observations
    lake = observed & (water >= np.ceil(region.mapping.water_vote_fraction * valid))
    return YearMask(year=year, lake=lake, observed=observed, probability=prob, looks=valid), grid


def clean_components(
    mask: np.ndarray, region: RegionConfig, dem: np.ndarray, slope: np.ndarray, pixel_area: float
) -> np.ndarray:
    """Remove components that are too small, too low, too steep or river-shaped."""
    labels, count = ndimage.label(mask, structure=EIGHT)
    if count == 0:
        return mask
    sizes = ndimage.sum_labels(mask, labels, np.arange(1, count + 1))
    # Size first (cheap); the per-component statistics below run only on what is left, which
    # is a small fraction of the (mostly one- or two-pixel) components.
    keep = sizes * pixel_area >= region.mapping.min_lake_area_m2
    objects = ndimage.find_objects(labels)
    for i in np.flatnonzero(keep):
        sl = objects[i]
        if sl is None:
            keep[i] = False
            continue
        comp = labels[sl] == i + 1
        elev = float(np.median(np.nan_to_num(dem[sl][comp])))
        med_slope = float(np.median(slope[sl][comp]))
        if elev < region.mapping.min_elevation_m or med_slope > region.mapping.max_slope_deg * 0.6:
            keep[i] = False
            continue
        # Elongation from the second moments: long thin components are river reaches.
        rr, cc = np.nonzero(comp)
        if rr.size >= 6:
            ev = np.linalg.eigvalsh(np.cov(np.stack([rr, cc])))
            if ev[0] > 0 and np.sqrt(ev[1] / ev[0]) > MAX_ELONGATION:
                keep[i] = False
    lut = np.concatenate([[False], keep])
    return lut[labels]


def glims_id(lon: float, lat: float) -> str:
    """GLIMS-style identifier: G + longitude*1000 (E) + latitude*1000 (N)."""
    return f"G{round(lon * 1000) % 360000:06d}E{round(lat * 1000):05d}N"


def polygons(mask: np.ndarray, grid: Grid) -> list:
    shapes = rasterio.features.shapes(
        mask.astype(np.uint8), mask=mask, transform=grid.transform, connectivity=8
    )
    return [shape(geom) for geom, value in shapes if value == 1]


def run(region: RegionConfig, years: list[int], *, method: str = "rules", tag: str = "") -> Path:
    grid = region.mapping_grid(water_stage.RESOLUTION)
    terrain = mapping_terrain(region, grid)
    # Where the shore is glacier ice, the ice bounds the lake: count it as seen (it is masked as
    # snow in every look, which would otherwise make every glacier-contact lake look unobserved).
    ice = cached_ice(region.paths, grid)
    px_area = grid.pixel_area_m2

    masks: dict[int, YearMask] = {}
    for year in years:
        try:
            ym, _ = year_mask(region, method, year, tag)
        except FileNotFoundError:
            log.warning("%d: no water outputs, skipped", year)
            continue
        lake = clean_components(ym.lake, region, terrain.dem, terrain.slope, px_area)
        masks[year] = YearMask(year, lake, ym.observed, ym.probability, ym.looks)
    if not masks:
        raise RuntimeError("no yearly masks to vectorise")

    # Persistence: a pixel belongs to a lake only if it was lake in at least MIN_LAKE_YEARS
    # years. This drops one-off detections (a shadow, a wet snowfield) without dropping lakes.
    lake_years = np.sum([m.lake for m in masks.values()], axis=0, dtype=np.int16)
    obs_years = np.sum([m.observed for m in masks.values()], axis=0, dtype=np.int16)
    persistent = lake_years >= MIN_LAKE_YEARS
    # The core is where the lake is in most observed years; it decides "observed" in years
    # when the lake was not detected at all.
    core = persistent & (lake_years >= 0.5 * np.maximum(obs_years, 1))
    footprint_labels, n_fp = ndimage.label(
        ndimage.binary_dilation(persistent, structure=EIGHT), structure=EIGHT
    )
    footprint_labels[~persistent] = 0
    out_dir = region.paths.lakes / (method + (f"@{tag}" if tag else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    write_raster(out_dir / "footprints.tif", footprint_labels.astype(np.int32), grid, nodata=0)

    # Footprint table: ID from the centroid of the persistent extent.
    index = np.arange(1, n_fp + 1)
    centroids = ndimage.center_of_mass(persistent, footprint_labels, index)
    rows = []
    for k, (r, c) in enumerate(centroids, start=1):
        x, y = grid.rowcol_to_xy(r, c)
        lon, lat = grid.to_lonlat(np.array([x]), np.array([y]))
        rows.append(
            {
                "footprint": k,
                "lake_id": glims_id(float(lon[0]), float(lat[0])),
                "lon": float(lon[0]),
                "lat": float(lat[0]),
            }
        )
    fp_table = pd.DataFrame(rows)
    fp_table.to_csv(out_dir / "footprints.csv", index=False)
    fp_to_id = dict(zip(fp_table.footprint, fp_table.lake_id, strict=True))
    slices = ndimage.find_objects(footprint_labels)

    # Yearly outlines and per-lake observations, lake by lake inside its bounding box.
    records = []
    geoms = []
    for year, ym in sorted(masks.items()):
        n_present = 0
        for k, sl in enumerate(slices, start=1):
            if sl is None:
                continue
            # Pad the box by one pixel so the shoreline ring fits.
            r0, c0 = max(0, sl[0].start - 1), max(0, sl[1].start - 1)
            box = (slice(r0, sl[0].stop + 1), slice(c0, sl[1].stop + 1))
            in_fp = footprint_labels[box] == k
            lake = ym.lake[box] & in_fp
            observed = ym.observed[box]
            # Ice counts as seen only outside the lake's persistent extent (never inside a lake).
            shore_seen = observed | (ice[box] & ~persistent[box])
            if lake.any():
                # A lake-year is complete when its shoreline was seen: the ring of pixels just
                # outside the detected lake (within or next to the footprint) must be observed.
                ring = ndimage.binary_dilation(lake, structure=EIGHT) & ~lake
                observed_share = float(shore_seen[ring].mean()) if ring.any() else 1.0
            else:
                ref = core[box] & in_fp
                ref = ref if ref.any() else in_fp
                observed_share = float(observed[ref].mean())
            looks = float(ym.looks[box][in_fp].mean())
            area_px = int(lake.sum())
            records.append(
                {
                    "lake_id": fp_to_id[k],
                    "year": year,
                    "area_m2": float(area_px * px_area),
                    "observed_share": observed_share,
                    "looks": looks,
                }
            )
            if area_px:
                n_present += 1
                sub = grid.window_grid(Window(box[1].start, box[0].start, lake.shape[1], lake.shape[0]))
                geom = unary_union(polygons(lake, sub))
                geoms.append(
                    {
                        "lake_id": fp_to_id[k],
                        "year": year,
                        "area_m2": float(area_px * px_area),
                        "geometry": geom,
                    }
                )
        log.info("%d: %d lakes", year, n_present)

    obs = pd.DataFrame(records)
    obs.to_parquet(out_dir / "observations.parquet", index=False)
    outlines = gpd.GeoDataFrame(geoms, crs=grid.crs)
    outlines["perimeter_m"] = outlines.geometry.length
    outlines.to_file(out_dir / "outlines.gpkg", driver="GPKG")
    log.info("Wrote %d outlines for %d lakes to %s", len(outlines), outlines.lake_id.nunique(), out_dir)
    return out_dir


def load_outlines(region: RegionConfig, method: str = "rules", tag: str = "") -> gpd.GeoDataFrame:
    return gpd.read_file(region.paths.lakes / (method + (f"@{tag}" if tag else "")) / "outlines.gpkg")


def load_observations(region: RegionConfig, method: str = "rules", tag: str = "") -> pd.DataFrame:
    return pd.read_parquet(
        region.paths.lakes / (method + (f"@{tag}" if tag else "")) / "observations.parquet"
    )


def footprints(region: RegionConfig, method: str = "rules", tag: str = "") -> tuple[np.ndarray, Grid]:
    data, grid = read_raster(region.paths.lakes / (method + (f"@{tag}" if tag else "")) / "footprints.tif")
    return data, grid
