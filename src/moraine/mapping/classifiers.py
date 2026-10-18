"""Per-scene water classifiers. Each returns a water probability in [0, 1] for every pixel
(NaN where the pixel cannot be judged), so the yearly aggregation treats them identically."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

import lightgbm as lgb
import numpy as np

from moraine.config import MappingSettings
from moraine.mapping.features import FEATURES, SceneFeatures

# Water absorbs near-infrared; even very turbid glacial lakes stay below this reflectance,
# while snow, ice and bright rock are far above it.
MAX_WATER_NIR = 0.15


class WaterClassifier(Protocol):
    name: str

    def probability(self, features: SceneFeatures) -> np.ndarray: ...


class RulesClassifier:
    """Threshold baseline used by most semi-automated inventories: NDWI and MNDWI above
    thresholds, low NIR, gentle slope, with cloud and terrain shadow already masked."""

    name = "rules"

    def __init__(self, settings: MappingSettings) -> None:
        self.settings = settings

    def probability(self, features: SceneFeatures) -> np.ndarray:
        v = features.values
        water = (
            (v["ndwi"] > self.settings.ndwi_threshold)
            & (v["mndwi"] > self.settings.mndwi_threshold)
            & (v["nir"] < MAX_WATER_NIR)
            & (v["slope"] < self.settings.max_slope_deg)
        )
        prob = water.astype(np.float32)
        prob[~features.valid] = np.nan
        return prob


class GBMClassifier:
    """Gradient-boosted trees on spectral, index and terrain features (see ``moraine.mapping.train``)."""

    name = "gbm"

    def __init__(self, booster: lgb.Booster, threshold: float = 0.5) -> None:
        self.booster = booster
        self.threshold = threshold

    @classmethod
    def load(cls, path: Path) -> GBMClassifier:
        meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        if tuple(meta["features"]) != FEATURES:
            raise ValueError(f"model at {path} was trained on different features")
        return cls(lgb.Booster(model_file=str(path)), threshold=float(meta.get("threshold", 0.5)))

    def probability(self, features: SceneFeatures) -> np.ndarray:
        valid = features.valid & ~np.isnan(features.values["green"])
        prob = np.full(valid.shape, np.nan, dtype=np.float32)
        if valid.any():
            raw = self.booster.predict(features.matrix(valid), num_threads=0)
            prob[valid] = np.asarray(raw, dtype=np.float32)
        return prob
