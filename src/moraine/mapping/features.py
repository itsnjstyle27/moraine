"""Per-pixel features shared by the rules baseline and the learned classifier."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from moraine.imagery.acquire import Observation
from moraine.terrain import cast_shadow_coarse, hillshade

EPS = 1e-6


def normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return ((a - b) / (a + b + EPS)).astype(np.float32)


def ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    """McFeeters (1996) NDWI: open water is positive, vegetation and soil negative."""
    return normalized_difference(green, nir)


def mndwi(green: np.ndarray, swir1: np.ndarray) -> np.ndarray:
    """Xu (2006) modified NDWI; identical in form to NDSI, so snow is also high."""
    return normalized_difference(green, swir1)


def awei_sh(
    blue: np.ndarray, green: np.ndarray, nir: np.ndarray, swir1: np.ndarray, swir2: np.ndarray
) -> np.ndarray:
    """Feyisa et al. (2014) automated water extraction index, shadow variant."""
    return (blue + 2.5 * green - 1.5 * (nir + swir1) - 0.25 * swir2).astype(np.float32)


@dataclass(frozen=True)
class Terrain:
    """Static terrain layers on the mapping grid."""

    dem: np.ndarray
    slope: np.ndarray
    aspect: np.ndarray
    tpi: np.ndarray  # elevation minus the mean of a ~450 m neighbourhood
    resolution: float

    @classmethod
    def build(cls, dem: np.ndarray, slope: np.ndarray, aspect: np.ndarray, resolution: float) -> Terrain:
        filled = np.where(np.isnan(dem), np.nanmean(dem), dem)
        size = max(3, round(450 / resolution) | 1)
        tpi = (filled - ndimage.uniform_filter(filled, size=size)).astype(np.float32)
        return cls(dem=dem, slope=slope, aspect=aspect, tpi=tpi, resolution=resolution)


FEATURES = (
    "blue",
    "green",
    "red",
    "nir",
    "swir1",
    "swir2",
    "ndwi",
    "mndwi",
    "ndvi",
    "awei_sh",
    "brightness",
    "ndwi_local",
    "elevation",
    "slope",
    "tpi",
    "illumination",
    "cast_shadow",
    "sun_elevation",
)


@dataclass
class SceneFeatures:
    """Feature stack for one observation, plus the masks needed to interpret it."""

    values: dict[str, np.ndarray]
    unusable: np.ndarray  # sensor flags (cloud, shadow, snow, no data)
    shadow: np.ndarray  # terrain cast shadow at this scene's sun position

    @property
    def valid(self) -> np.ndarray:
        """Pixels that can vote: usable and not in terrain shadow."""
        return ~self.unusable & ~self.shadow

    def matrix(self, mask: np.ndarray | None = None) -> np.ndarray:
        cols = [self.values[name] if mask is None else self.values[name][mask] for name in FEATURES]
        return np.stack([c.ravel() for c in cols], axis=1).astype(np.float32)


def scene_features(obs: Observation, terrain: Terrain, shadow_buffer_px: int = 1) -> SceneFeatures:
    b = obs.bands
    acq = obs.acquisition
    shadow = cast_shadow_coarse(terrain.dem, terrain.resolution, acq.sun_azimuth, acq.sun_elevation)
    if shadow_buffer_px > 0:
        shadow = ndimage.binary_dilation(shadow, iterations=shadow_buffer_px)
    nd = ndwi(b["green"], b["nir"])
    values = {
        **{k: b[k] for k in ("blue", "green", "red", "nir", "swir1", "swir2")},
        "ndwi": nd,
        "mndwi": mndwi(b["green"], b["swir1"]),
        "ndvi": normalized_difference(b["nir"], b["red"]),
        "awei_sh": awei_sh(b["blue"], b["green"], b["nir"], b["swir1"], b["swir2"]),
        "brightness": ((b["blue"] + b["green"] + b["red"]) / 3).astype(np.float32),
        "ndwi_local": ndimage.uniform_filter(np.nan_to_num(nd, nan=-1.0), size=3).astype(np.float32),
        "elevation": terrain.dem,
        "slope": terrain.slope,
        "tpi": terrain.tpi,
        "illumination": hillshade(terrain.slope, terrain.aspect, acq.sun_azimuth, acq.sun_elevation),
        "cast_shadow": shadow.astype(np.float32),
        "sun_elevation": np.full(terrain.dem.shape, acq.sun_elevation, dtype=np.float32),
    }
    return SceneFeatures(values=values, unusable=obs.unusable, shadow=shadow)
