"""Empirical relations for lake volume and outburst peak discharge.

Volume from area (Huggel et al. 2002): mean depth D = 0.104 A^0.42, so V = 0.104 A^1.42, with A
in m2 and V in m3. Area-volume scaling has large scatter (Cook and Quincey 2015), so a factor-of-
two range is reported around the central value.

Peak discharge from released volume, as tabulated by Mergili and Schneider (2011, corrigendum
2012):

* Costa (1985): Qp = 672 (V / 1e6)^0.56
* Walder and O'Connor (1997): Qp = 1.6 V^0.46
* Walder and O'Connor (1997): Qp = 0.99 (V D)^0.40
* Huggel et al. (2002), moraine dams, worst case: Qp = 2 V / t with t = 1000 s

The first three come from dam-breach records and agree within a factor of two; the low and
central estimates are their minimum and median. Huggel's relation assumes near-instantaneous
failure and is reported as the worst case.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

VOLUME_RANGE_FACTOR = 2.0
HUGGEL_DRAINAGE_TIME_S = 1000.0
# Share of the lake volume released by a breach (low, central, high). A breach rarely drains a
# moraine-dammed lake completely; South Lhonak lost about three quarters of its volume in 2023.
RELEASE_FRACTION = (0.3, 0.6, 1.0)


def mean_depth_m(area_m2: float) -> float:
    return 0.104 * area_m2**0.42


def volume_m3(area_m2: float) -> float:
    return 0.104 * area_m2**1.42


def volume_range_m3(area_m2: float) -> tuple[float, float, float]:
    v = volume_m3(area_m2)
    return v / VOLUME_RANGE_FACTOR, v, v * VOLUME_RANGE_FACTOR


@dataclass(frozen=True)
class PeakDischarge:
    costa_1985: float
    walder_oconnor_v: float
    walder_oconnor_vd: float
    huggel_2002: float

    @property
    def low(self) -> float:
        return min(self.costa_1985, self.walder_oconnor_v, self.walder_oconnor_vd)

    @property
    def central(self) -> float:
        return float(np.median([self.costa_1985, self.walder_oconnor_v, self.walder_oconnor_vd]))

    @property
    def high(self) -> float:
        return self.huggel_2002


def peak_discharge(released_m3: float, depth_m: float) -> PeakDischarge:
    v = max(released_m3, 1.0)
    return PeakDischarge(
        costa_1985=672.0 * (v / 1e6) ** 0.56,
        walder_oconnor_v=1.6 * v**0.46,
        walder_oconnor_vd=0.99 * (v * max(depth_m, 0.5)) ** 0.40,
        huggel_2002=2.0 * v / HUGGEL_DRAINAGE_TIME_S,
    )
