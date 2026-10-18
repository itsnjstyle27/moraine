"""Flood wave routing along the flow path (Muskingum-Cunge).

Each reach between stations is a Muskingum element whose parameters come from the reach
hydraulics at a reference discharge (Cunge 1969): the travel time K = dx / c with the kinematic
wave celerity c = 5/3 v of a wide channel, and the weighting X = 1/2 - Q / (2 B S c dx), which
makes the scheme's numerical diffusion match the physical attenuation of the wave. Reaches
are split into sub-reaches so that K is close to the time step (Courant number near one).

The recursion O[t] = C0 I[t] + C1 I[t-1] + C2 O[t-1] is a first-order IIR filter, so each
sub-reach is a single ``scipy.signal.lfilter`` call.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.signal import lfilter

MIN_CELERITY = 0.5
MAX_CELERITY = 25.0


@dataclass(frozen=True)
class ReachHydraulics:
    length: float  # m
    celerity: float  # m/s
    top_width: float  # m
    slope: float
    reference_discharge: float  # m3/s


def triangular_hydrograph(
    volume_m3: float, peak_m3s: float, dt: float, rise_fraction: float = 1 / 3
) -> np.ndarray:
    """Outflow at the breach: a triangle with the given volume and peak."""
    duration = 2.0 * volume_m3 / peak_m3s
    t = np.arange(0.0, duration + dt, dt)
    rise = duration * rise_fraction
    q = np.where(t <= rise, peak_m3s * t / rise, peak_m3s * (duration - t) / (duration - rise))
    return np.clip(q, 0.0, None)


def muskingum_cunge_coefficients(
    reach: ReachHydraulics, dt: float
) -> tuple[list[tuple[float, float, float]], int]:
    """Coefficients (C0, C1, C2) for each sub-reach and the number of sub-reaches."""
    c = min(max(reach.celerity, MIN_CELERITY), MAX_CELERITY)
    k_total = reach.length / c
    n_sub = max(1, math.ceil(k_total / dt))
    dx = reach.length / n_sub
    k = dx / c
    x = 0.5 - reach.reference_discharge / (2.0 * max(reach.top_width, 1.0) * max(reach.slope, 1e-4) * c * dx)
    x = min(max(x, 0.0), 0.5)
    denom = 2.0 * k * (1.0 - x) + dt
    c0 = (dt - 2.0 * k * x) / denom
    c1 = (dt + 2.0 * k * x) / denom
    c2 = (2.0 * k * (1.0 - x) - dt) / denom
    return [(c0, c1, c2)] * n_sub, n_sub


def route_reach(inflow: np.ndarray, reach: ReachHydraulics, dt: float) -> np.ndarray:
    coeffs, _ = muskingum_cunge_coefficients(reach, dt)
    q = inflow
    for c0, c1, c2 in coeffs:
        q = lfilter([c0, c1], [1.0, -c2], q)
        q = np.clip(q, 0.0, None)
    return q


def front_arrival(q: np.ndarray, dt: float, fraction: float = 0.05, floor: float = 20.0) -> float | None:
    """Time at which the discharge first exceeds ``fraction`` of its peak (and ``floor``)."""
    threshold = max(fraction * float(np.max(q)), floor)
    above = np.flatnonzero(q >= threshold)
    return float(above[0] * dt) if above.size else None
