"""Sensor definitions: band names, reflectance scaling and quality masks.

Both sensors are reduced to the same six reflective bands and one boolean "unusable" mask, so
everything downstream is sensor-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

SensorName = Literal["landsat", "sentinel2"]
BANDS = ("blue", "green", "red", "nir", "swir1", "swir2")


@dataclass(frozen=True)
class Sensor:
    name: SensorName
    collection: str
    assets: dict[str, str]  # common band name -> STAC asset key
    qa_asset: str
    native_resolution: float
    band_resolution: dict[str, float] | None = None  # per common band name, when it differs

    def resolution_of(self, band: str) -> float:
        return (self.band_resolution or {}).get(band, self.native_resolution)

    def reflectance(self, band: str, dn: np.ndarray, properties: dict[str, object]) -> np.ndarray:
        raise NotImplementedError

    def cloud(self, qa: np.ndarray) -> np.ndarray:
        """Cloud and cirrus flags (the ones a spectral water test may overrule)."""
        raise NotImplementedError

    def hard_obscured(self, qa: np.ndarray) -> np.ndarray:
        """No data or saturation: never overruled."""
        raise NotImplementedError

    def obscured(self, qa: np.ndarray) -> np.ndarray:
        """True where the ground is not seen according to the sensor's own flags."""
        return self.hard_obscured(qa) | self.cloud(qa) | self.cloud_shadow(qa)

    def cloud_shadow(self, qa: np.ndarray) -> np.ndarray:
        """Cloud-shadow flags. Masks also put these on dark water, so a strict water test may
        overrule them."""
        raise NotImplementedError

    def snow(self, qa: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def unusable(self, qa: np.ndarray) -> np.ndarray:
        """True where a pixel cannot vote on water: obscured, or snow (a snow-covered lake is unknown)."""
        return self.obscured(qa) | self.snow(qa)


# Bright, silt-laden glacial lakes are routinely flagged as cloud (and sometimes snow) by the
# sensors' own masks. Clouds are bright in the shortwave infrared and snow in the near infrared,
# while water absorbs both, so a pixel that is dark in both and has positive NDWI is water.
WATER_MAX_NIR = 0.12
WATER_MAX_SWIR1 = 0.06
WATER_MIN_NDWI = 0.10
# Overruling a cloud-shadow flag needs clearly open water: shadowed snow can be dark in NIR too,
# but its NDWI stays low.
SHADOWED_WATER_MIN_NDWI = 0.30


def water_like(bands: dict[str, np.ndarray]) -> np.ndarray:
    green, nir, swir1 = bands["green"], bands["nir"], bands["swir1"]
    with np.errstate(invalid="ignore", divide="ignore"):
        ndwi = (green - nir) / (green + nir)
    return (nir < WATER_MAX_NIR) & (swir1 < WATER_MAX_SWIR1) & (ndwi > WATER_MIN_NDWI)


def open_water_like(bands: dict[str, np.ndarray]) -> np.ndarray:
    """The stricter test used against cloud-shadow flags."""
    green, nir = bands["green"], bands["nir"]
    with np.errstate(invalid="ignore", divide="ignore"):
        ndwi = (green - nir) / (green + nir)
    return water_like(bands) & (ndwi > SHADOWED_WATER_MIN_NDWI)


class _Landsat(Sensor):
    # Collection 2 Level-2 surface reflectance: SR = DN * 2.75e-5 - 0.2
    SCALE = 2.75e-5
    OFFSET = -0.2

    # QA_PIXEL bits
    FILL = 1 << 0
    DILATED_CLOUD = 1 << 1
    CIRRUS = 1 << 2
    CLOUD = 1 << 3
    CLOUD_SHADOW = 1 << 4
    SNOW = 1 << 5

    def reflectance(self, band: str, dn: np.ndarray, properties: dict[str, object]) -> np.ndarray:
        out = dn.astype(np.float32) * self.SCALE + self.OFFSET
        out[dn == 0] = np.nan
        return out

    def cloud(self, qa: np.ndarray) -> np.ndarray:
        # The "dilated cloud" bit is only a safety buffer drawn around clouds; it is ignored.
        return (qa & (self.CLOUD | self.CIRRUS)) != 0

    def hard_obscured(self, qa: np.ndarray) -> np.ndarray:
        return (qa == 0) | ((qa & self.FILL) != 0)

    def cloud_shadow(self, qa: np.ndarray) -> np.ndarray:
        return (qa & self.CLOUD_SHADOW) != 0

    def snow(self, qa: np.ndarray) -> np.ndarray:
        return (qa & self.SNOW) != 0


class _Sentinel2(Sensor):
    # Scene classification (SCL) classes that make a pixel unusable.
    SCL_NODATA = 0
    SCL_SATURATED = 1
    SCL_CLOUD_SHADOW = 3
    SCL_CLOUD_MEDIUM = 8
    SCL_CLOUD_HIGH = 9
    SCL_CIRRUS = 10
    SCL_SNOW = 11
    _HARD = (SCL_NODATA, SCL_SATURATED)
    _CLOUD = (SCL_CLOUD_MEDIUM, SCL_CLOUD_HIGH, SCL_CIRRUS)

    def reflectance(self, band: str, dn: np.ndarray, properties: dict[str, object]) -> np.ndarray:
        # From processing baseline 04.00 (January 2022) L2A digital numbers carry a +1000 offset.
        baseline = float(str(properties.get("s2:processing_baseline", "0")) or 0)
        offset = 1000.0 if baseline >= 4.0 else 0.0
        out = (dn.astype(np.float32) - offset) / 10000.0
        out[dn == 0] = np.nan
        return out

    def cloud(self, qa: np.ndarray) -> np.ndarray:
        return np.isin(qa, self._CLOUD)

    def hard_obscured(self, qa: np.ndarray) -> np.ndarray:
        return np.isin(qa, self._HARD)

    def cloud_shadow(self, qa: np.ndarray) -> np.ndarray:
        return qa == self.SCL_CLOUD_SHADOW

    def snow(self, qa: np.ndarray) -> np.ndarray:
        return qa == self.SCL_SNOW


LANDSAT = _Landsat(
    name="landsat",
    collection="landsat-c2-l2",
    assets={
        "blue": "blue",
        "green": "green",
        "red": "red",
        "nir": "nir08",
        "swir1": "swir16",
        "swir2": "swir22",
    },
    qa_asset="qa_pixel",
    native_resolution=30.0,
)

SENTINEL2 = _Sentinel2(
    name="sentinel2",
    collection="sentinel-2-l2a",
    # B8A (narrow NIR, 20 m) matches Landsat's NIR band better than the broad 10 m B08.
    assets={"blue": "B02", "green": "B03", "red": "B04", "nir": "B8A", "swir1": "B11", "swir2": "B12"},
    qa_asset="SCL",
    native_resolution=10.0,
    band_resolution={"nir": 20.0, "swir1": 20.0, "swir2": 20.0},
)

SENSORS: dict[str, Sensor] = {"landsat": LANDSAT, "sentinel2": SENTINEL2}


def sensor_for_collection(collection: str) -> Sensor:
    for sensor in SENSORS.values():
        if sensor.collection == collection:
            return sensor
    raise KeyError(collection)
