"""Outburst hazard of a glacial lake: transparent factor scores and their weighted sum.

Each factor is mapped to [0, 1] with a documented transform, so every score in the app can be
explained ("this lake scores 0.8 on glacier contact because it touches the glacier"). The
factors follow established regional GLOF assessments (e.g. Mergili and Schneider 2011;
Rounce et al. 2016; Allen et al. 2019): what can trigger an outburst (ice and rock falling into
the lake, a calving glacier front), how susceptible the dam is (a steep outlet), how much water
would be released (volume) and whether the hazard is increasing (growth).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
from scipy import ndimage

from moraine.flood import empirical

STEEP_SLOPE_DEG = 30.0
TRIGGER_RADIUS_M = 1000.0
TRIGGER_MIN_RISE_M = 50.0
CONTACT_M = 60.0
CONTACT_FAR_M = 500.0


@dataclass(frozen=True)
class FactorSpec:
    key: str
    label: str
    unit: str
    weight: float
    explanation: str


FACTORS: tuple[FactorSpec, ...] = (
    FactorSpec(
        "volume",
        "Lake volume",
        "million m³",
        0.25,
        "Estimated from area (Huggel et al. 2002). Scores 0 at 0.1 and 1 at 100 million m³ on a log scale.",
    ),
    FactorSpec(
        "growth",
        "Area growth",
        "% per decade",
        0.20,
        "Theil-Sen trend relative to the lake's mean area. Scores 1 at 50% per decade; halved when the trend is not significant.",
    ),
    FactorSpec(
        "glacier_contact",
        "Glacier contact",
        "m to ice",
        0.15,
        "Distance from the shore to glacier ice. Calving and ice falls are common triggers. Scores 1 when touching, 0 beyond 500 m.",
    ),
    FactorSpec(
        "trigger_slopes",
        "Steep slopes above",
        "% of surroundings",
        0.20,
        "Share of the terrain within 1 km that is steeper than 30° and above the lake: rock and ice avalanche sources. Scores 1 at 40%.",
    ),
    FactorSpec(
        "outlet_gradient",
        "Outlet steepness",
        "m per km",
        0.12,
        "Gradient of the first 500 m below the outlet, a proxy for a steep, erodible moraine dam. Scores 0 below 20 and 1 above 200 m/km.",
    ),
    FactorSpec(
        "upstream_lakes",
        "Lakes upstream",
        "million m³",
        0.08,
        "Volume of lakes whose flood path runs into this lake (cascades). Scores 1 at 50 million m³ on a log scale.",
    ),
)
WEIGHTS = {f.key: f.weight for f in FACTORS}
assert math.isclose(sum(WEIGHTS.values()), 1.0)


@dataclass
class LakeFactors:
    volume_mcm: float
    growth_pct_decade: float | None
    growth_significant: bool
    distance_to_ice_m: float
    trigger_share: float
    outlet_gradient_m_km: float | None
    upstream_volume_mcm: float

    def as_dict(self) -> dict[str, float | bool | None]:
        return asdict(self)


def _clip01(value: float) -> float:
    return float(min(1.0, max(0.0, value)))


def _log_score(value: float, low: float, high: float) -> float:
    if value <= 0:
        return 0.0
    return _clip01((math.log10(value) - math.log10(low)) / (math.log10(high) - math.log10(low)))


def factor_scores(f: LakeFactors) -> dict[str, float]:
    growth = 0.0
    if f.growth_pct_decade is not None:
        growth = _clip01(f.growth_pct_decade / 50.0) * (1.0 if f.growth_significant else 0.5)
    contact = (
        1.0
        if f.distance_to_ice_m <= CONTACT_M
        else _clip01(1 - (f.distance_to_ice_m - CONTACT_M) / (CONTACT_FAR_M - CONTACT_M))
    )
    outlet = 0.0 if f.outlet_gradient_m_km is None else _clip01((f.outlet_gradient_m_km - 20.0) / 180.0)
    return {
        "volume": _log_score(f.volume_mcm, 0.1, 100.0),
        "growth": growth,
        "glacier_contact": contact,
        "trigger_slopes": _clip01(f.trigger_share / 0.4),
        "outlet_gradient": outlet,
        "upstream_lakes": _clip01(math.log10(1 + f.upstream_volume_mcm) / math.log10(1 + 50.0)),
    }


def hazard_score(scores: dict[str, float]) -> float:
    return float(sum(WEIGHTS[k] * scores[k] for k in WEIGHTS))


def factor_values(f: LakeFactors) -> dict[str, float | None]:
    """The raw value shown next to each factor, in the factor's unit."""
    return {
        "volume": f.volume_mcm,
        "growth": f.growth_pct_decade,
        "glacier_contact": f.distance_to_ice_m,
        "trigger_slopes": 100.0 * f.trigger_share,
        "outlet_gradient": f.outlet_gradient_m_km,
        "upstream_lakes": f.upstream_volume_mcm,
    }


# -- terrain-derived factors ----------------------------------------------------------------


def terrain_factors(
    lake: np.ndarray, dem: np.ndarray, slope: np.ndarray, ice: np.ndarray, resolution: float
) -> tuple[float, float, float]:
    """(lake elevation, distance from the shore to ice in metres, trigger share) for one lake,
    given window arrays that extend at least ``TRIGGER_RADIUS_M`` beyond the lake."""
    elevation = float(np.nanmedian(dem[lake]))
    shore = ndimage.binary_dilation(lake, iterations=1) & ~lake
    ice_outside = ice & ~lake
    if ice_outside.any():
        distance = ndimage.distance_transform_edt(~ice_outside) * resolution
        d_ice = float(distance[shore].min()) if shore.any() else float(distance[lake].min())
    else:
        d_ice = float("inf")
    radius_px = round(TRIGGER_RADIUS_M / resolution)
    yy, xx = np.ogrid[-radius_px : radius_px + 1, -radius_px : radius_px + 1]
    disk = xx * xx + yy * yy <= radius_px * radius_px
    ring = ndimage.binary_dilation(lake, structure=disk) & ~lake
    above = np.nan_to_num(dem, nan=-1e9) > elevation + TRIGGER_MIN_RISE_M
    trigger = ring & (slope >= STEEP_SLOPE_DEG) & above
    share = float(trigger.sum() / ring.sum()) if ring.any() else 0.0
    return elevation, d_ice, share


def volume_mcm(area_km2: float) -> float:
    return empirical.volume_m3(area_km2 * 1e6) / 1e6
