"""Compare Moraine lake maps with independent published inventories.

Three views of agreement, because each hides something the others show:

* **Pixel level** (precision, recall, F1, IoU on the 30 m grid over high terrain): overall
  overlap, dominated by large lakes.
* **Lake level** (detection rate by size class, share of our lakes confirmed): whether small
  lakes are found and whether our extra lakes are real.
* **Area agreement** for matched lakes (median relative error and bias): what the time series
  depends on.

Multi-year reference products (for example the 2016-17 median outlines) are compared with a
multi-year Moraine mask built the same way: water votes summed over the period's years.
"""

from __future__ import annotations

import itertools
from dataclasses import asdict, dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features

from moraine.config import RegionConfig
from moraine.grid import Grid
from moraine.pipeline import water as water_stage
from moraine.pipeline.lakes import clean_components, polygons
from moraine.pipeline.water import mapping_terrain

SIZE_CLASSES_KM2 = (0.009, 0.05, 0.1, 0.5, 1.0, np.inf)


@dataclass
class PixelScores:
    precision: float
    recall: float
    f1: float
    iou: float


def period_mask(
    region: RegionConfig, method: str, years: list[int], tag: str = ""
) -> tuple[np.ndarray, Grid]:
    """Lake mask from water votes pooled over several years (a multi-year median)."""
    water = valid = None
    grid = None
    for year in years:
        w, v, _, grid = water_stage.load_year(region, method, year, tag=tag)
        water = w if water is None else water + w
        valid = v if valid is None else valid + v
    assert water is not None and valid is not None and grid is not None
    observed = valid >= region.scenes.min_valid_observations
    lake = observed & (water >= np.ceil(region.mapping.water_vote_fraction * valid))
    terrain = mapping_terrain(region, grid)
    return clean_components(lake, region, terrain.dem, terrain.slope, grid.pixel_area_m2), grid


def mask_to_outlines(mask: np.ndarray, grid: Grid) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(geometry=polygons(mask, grid), crs=grid.crs)


def rasterize(outlines: gpd.GeoDataFrame, grid: Grid) -> np.ndarray:
    if outlines.empty:
        return np.zeros(grid.shape, dtype=bool)
    return rasterio.features.rasterize(
        ((g, 1) for g in outlines.to_crs(grid.crs).geometry),
        out_shape=grid.shape,
        transform=grid.transform,
        fill=0,
        dtype="uint8",
    ).astype(bool)


def pixel_scores(ours: np.ndarray, ref: np.ndarray, within: np.ndarray) -> PixelScores:
    tp = float(np.sum(ours & ref & within))
    fp = float(np.sum(ours & ~ref & within))
    fn = float(np.sum(~ours & ref & within))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    iou = tp / (tp + fp + fn) if tp + fp + fn else 0.0
    return PixelScores(precision, recall, f1, iou)


def size_class(area_km2: float) -> str:
    for lo, hi in itertools.pairwise(SIZE_CLASSES_KM2):
        if lo <= area_km2 < hi:
            return f"{lo:g}-{hi:g}" if np.isfinite(hi) else f">{lo:g}"
    return f"<{SIZE_CLASSES_KM2[0]:g}"


def lake_level(ours: gpd.GeoDataFrame, ref: gpd.GeoDataFrame, min_area_m2: float) -> dict[str, object]:
    """Detection rate of reference lakes by size and area agreement of matched lakes."""
    ours = ours.reset_index(drop=True)
    ref = ref[ref.geometry.area >= min_area_m2].reset_index(drop=True)
    joined = gpd.sjoin(ref[["geometry"]], ours[["geometry"]], how="left", predicate="intersects")
    detected = joined.groupby(level=0)["index_right"].apply(lambda s: s.notna().any())
    ref = ref.assign(
        detected=detected.reindex(ref.index).fillna(False).astype(bool), area_km2=ref.geometry.area / 1e6
    )
    ref["size_class"] = ref.area_km2.map(size_class)

    # Area agreement: each reference lake vs the union of our outlines touching it.
    matches = []
    for ri, group in joined.dropna(subset=["index_right"]).groupby(level=0):
        ref_area = float(ref.geometry.iloc[ri].area)
        our_area = float(ours.geometry.iloc[group.index_right.astype(int).unique()].union_all().area)
        matches.append({"ref_area_km2": ref_area / 1e6, "our_area_km2": our_area / 1e6})
    m = pd.DataFrame(matches)
    if not m.empty:
        m["rel_error"] = (m.our_area_km2 - m.ref_area_km2) / m.ref_area_km2
        m["size_class"] = m.ref_area_km2.map(size_class)

    confirmed = (
        gpd.sjoin(ours[["geometry"]], ref[["geometry"]], how="left", predicate="intersects")
        .groupby(level=0)["index_right"]
        .apply(lambda s: s.notna().any())
    )
    big_ours = ours[ours.geometry.area >= min_area_m2]
    by_class = (
        ref.groupby("size_class", sort=False)
        .agg(reference_lakes=("detected", "size"), detected=("detected", "sum"))
        .assign(detection_rate=lambda d: d.detected / d.reference_lakes)
    )
    area = {}
    if not m.empty:
        area = {
            "matched_lakes": len(m),
            "median_rel_error": float(m.rel_error.median()),
            "median_abs_rel_error": float(m.rel_error.abs().median()),
            "by_size": m.groupby("size_class")
            .rel_error.agg(["count", "median", lambda s: s.abs().median()])
            .rename(columns={"<lambda_0>": "median_abs"})
            .round(4)
            .to_dict(orient="index"),
        }
    return {
        "reference_lakes": len(ref),
        "detected": int(ref.detected.sum()),
        "detection_rate": float(ref.detected.mean()) if len(ref) else 0.0,
        "detection_by_size": by_class.round(4).to_dict(orient="index"),
        "our_lakes": len(big_ours),
        "our_lakes_confirmed": float(confirmed.reindex(big_ours.index).fillna(False).astype(bool).mean())
        if len(big_ours)
        else 0.0,
        "area": area,
    }


def compare(
    region: RegionConfig, method: str, years: list[int], reference: gpd.GeoDataFrame, tag: str = ""
) -> dict[str, object]:
    mask, grid = period_mask(region, method, years, tag)
    terrain = mapping_terrain(region, grid)
    within = np.nan_to_num(terrain.dem) >= region.mapping.min_elevation_m
    ref = reference.to_crs(grid.crs)
    ref_mask = rasterize(ref, grid)
    ours = mask_to_outlines(mask, grid)
    return {
        "method": method,
        "years": years,
        "pixel": asdict(pixel_scores(mask, ref_mask, within)),
        "lakes": lake_level(ours, ref, region.mapping.min_lake_area_m2),
    }
