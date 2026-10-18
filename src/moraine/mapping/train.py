"""Train the gradient-boosted water classifier on Glacial Lake Observatory labels.

Training data come from a region (default: Khumbu, Nepal) that never overlaps an evaluation
region. For each selected acquisition, GLO outlines of the same year are rasterised onto the
30 m grid; a one-pixel ring around every outline is left out because mixed pixels there have
no reliable label. Negatives over-sample the confusing cases (bright snow, dark shadow, wet
river beds) so the model sees them often enough to learn them.

Cross-validation groups pixels into 6 km spatial blocks, because neighbouring pixels are nearly
duplicates and random splits would overstate accuracy.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import lightgbm as lgb
import numpy as np
import pandas as pd
import rasterio.features
from rasterio.errors import RasterioIOError
from scipy import ndimage
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score

from moraine.config import RegionConfig
from moraine.imagery.acquire import read_observation
from moraine.log import get_logger
from moraine.mapping.features import FEATURES, scene_features
from moraine.pipeline.scenes import load_selection, sensors_for_year
from moraine.pipeline.water import READ_MARGIN_M, RESOLUTION, mapping_terrain
from moraine.references import load_glo_nepal
from moraine.terrain import high_terrain_windows

log = get_logger(__name__)

BLOCK_M = 6000.0
MAX_POS_PER_SCENE = 20000
NEG_PER_POS = 4
SEED = 7

PARAMS = {
    "objective": "binary",
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_data_in_leaf": 200,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "verbose": -1,
    "seed": SEED,
}
ROUNDS = 400


@dataclass
class TrainingSet:
    X: np.ndarray
    y: np.ndarray
    block: np.ndarray
    scene: np.ndarray
    sensor: np.ndarray


def label_raster(
    outlines: gpd.GeoDataFrame, grid_shape: tuple[int, int], transform: object
) -> tuple[np.ndarray, np.ndarray]:
    """Lake label (1 inside an outline) and an "ignore" ring of mixed pixels on the boundary."""
    if outlines.empty:
        zeros = np.zeros(grid_shape, dtype=bool)
        return zeros, zeros
    lake = rasterio.features.rasterize(
        ((geom, 1) for geom in outlines.geometry),
        out_shape=grid_shape,
        transform=transform,
        fill=0,
        dtype="uint8",
    ).astype(bool)
    touched = rasterio.features.rasterize(
        ((geom.boundary, 1) for geom in outlines.geometry),
        out_shape=grid_shape,
        transform=transform,
        fill=0,
        all_touched=True,
        dtype="uint8",
    ).astype(bool)
    ring = touched | (ndimage.binary_dilation(lake) & ~ndimage.binary_erosion(lake))
    return lake, ring


def build_training_set(region: RegionConfig, years: list[int]) -> TrainingSet:
    rng = np.random.default_rng(SEED)
    grid = region.mapping_grid(RESOLUTION)
    terrain = mapping_terrain(region, grid)
    windows = high_terrain_windows(np.nan_to_num(terrain.dem), region.mapping.min_elevation_m - READ_MARGIN_M)
    glo = load_glo_nepal(region.mapping_bbox).to_crs(grid.crs)
    rows, cols = np.mgrid[0 : grid.height, 0 : grid.width]
    blocks_per_row = int(np.ceil(grid.width * grid.resolution / BLOCK_M))
    block_id = (rows * grid.resolution // BLOCK_M).astype(np.int32) * blocks_per_row + (
        cols * grid.resolution // BLOCK_M
    ).astype(np.int32)
    high = np.nan_to_num(terrain.dem) >= region.mapping.min_elevation_m

    X, y, blocks, scenes, sensors = [], [], [], [], []
    scene_index = 0
    for year in years:
        lake, ring = label_raster(glo[year == glo.AREA_YEAR], grid.shape, grid.transform)
        for sensor in sensors_for_year(year):
            for acq in load_selection(region, sensor, year):
                try:
                    obs = read_observation(acq, grid, windows)
                except RasterioIOError as exc:
                    log.warning("Skipping %s: unreadable (%s)", acq.id, str(exc)[:100])
                    continue
                feats = scene_features(obs, terrain, region.mapping.shadow_buffer_px)
                usable = feats.valid & high & ~ring & ~np.isnan(feats.values["green"])
                pos = np.flatnonzero((usable & lake).ravel())
                neg_all = usable & ~lake
                hard = neg_all & (
                    (feats.values["ndwi"] > 0.0)
                    | (feats.values["brightness"] < 0.08)
                    | (feats.values["mndwi"] > 0.5)
                )
                n_pos = min(len(pos), MAX_POS_PER_SCENE)
                if n_pos == 0:
                    continue
                pos = rng.choice(pos, n_pos, replace=False)
                hard_idx = np.flatnonzero(hard.ravel())
                easy_idx = np.flatnonzero((neg_all & ~hard).ravel())
                n_hard = min(len(hard_idx), n_pos * NEG_PER_POS // 2)
                n_easy = min(len(easy_idx), n_pos * NEG_PER_POS - n_hard)
                neg = np.concatenate(
                    [rng.choice(hard_idx, n_hard, replace=False), rng.choice(easy_idx, n_easy, replace=False)]
                )
                idx = np.concatenate([pos, neg])
                mask = np.zeros(grid.shape, dtype=bool).ravel()
                mask[idx] = True
                mask = mask.reshape(grid.shape)
                X.append(feats.matrix(mask))
                labels = lake[mask]
                y.append(labels.astype(np.uint8))
                blocks.append(block_id[mask])
                scenes.append(np.full(labels.size, scene_index, dtype=np.int32))
                sensors.append(np.full(labels.size, 0 if sensor == "landsat" else 1, dtype=np.int8))
                log.info("%s: %d lake / %d other pixels", acq.id, n_pos, len(neg))
                scene_index += 1
    if not X:
        raise RuntimeError("no training pixels; run `moraine scenes --region khumbu` first")
    return TrainingSet(
        np.concatenate(X),
        np.concatenate(y),
        np.concatenate(blocks),
        np.concatenate(scenes),
        np.concatenate(sensors),
    )


def spatial_folds(blocks: np.ndarray, k: int = 5) -> np.ndarray:
    rng = np.random.default_rng(SEED)
    unique = np.unique(blocks)
    assignment = dict(zip(unique, rng.permutation(len(unique)) % k, strict=True))
    return np.vectorize(assignment.get)(blocks)


def cross_validate(ts: TrainingSet, k: int = 5) -> tuple[np.ndarray, dict[str, float]]:
    folds = spatial_folds(ts.block, k)
    oof = np.zeros(len(ts.y), dtype=np.float32)
    for fold in range(k):
        train, test = folds != fold, folds == fold
        booster = lgb.train(
            PARAMS, lgb.Dataset(ts.X[train], ts.y[train], feature_name=list(FEATURES)), ROUNDS
        )
        oof[test] = booster.predict(ts.X[test])
    thresholds = np.linspace(0.2, 0.8, 25)
    f1s = [f1_score(ts.y, oof >= t) for t in thresholds]
    best = float(thresholds[int(np.argmax(f1s))])
    pred = oof >= best
    metrics = {
        "threshold": best,
        "f1": float(f1_score(ts.y, pred)),
        "precision": float(precision_score(ts.y, pred)),
        "recall": float(recall_score(ts.y, pred)),
        "average_precision": float(average_precision_score(ts.y, oof)),
    }
    for code, name in ((0, "landsat"), (1, "sentinel2")):
        sel = ts.sensor == code
        if sel.any():
            metrics[f"f1_{name}"] = float(f1_score(ts.y[sel], pred[sel]))
    return oof, metrics


def train(region: RegionConfig, years: list[int], out: Path) -> dict[str, object]:
    ts = build_training_set(region, years)
    log.info(
        "Training set: %d pixels (%d lake), %d scenes, %d spatial blocks",
        len(ts.y),
        int(ts.y.sum()),
        int(ts.scene.max()) + 1,
        len(np.unique(ts.block)),
    )
    _, metrics = cross_validate(ts)
    log.info("Spatial CV: %s", {k: round(v, 3) for k, v in metrics.items()})
    booster = lgb.train(PARAMS, lgb.Dataset(ts.X, ts.y, feature_name=list(FEATURES)), ROUNDS)
    out.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(out))
    importance = pd.Series(booster.feature_importance("gain"), index=list(FEATURES)).sort_values(
        ascending=False
    )
    meta: dict[str, object] = {
        "features": list(FEATURES),
        "threshold": metrics["threshold"],
        "training_region": region.name,
        "training_years": years,
        "pixels": len(ts.y),
        "lake_pixels": int(ts.y.sum()),
        "scenes": int(ts.scene.max()) + 1,
        "cv": metrics,
        "importance_gain": {k: round(float(v), 1) for k, v in importance.items()},
        "params": PARAMS,
        "rounds": ROUNDS,
        "labels": "Glacial Lake Observatory v1.02 (Rawlins et al. 2026), CC BY 4.0",
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta
