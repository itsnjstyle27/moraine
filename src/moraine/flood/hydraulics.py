"""Steady normal-depth hydraulics on DEM cross-sections (Manning's equation).

At each station along the flow path a cross-section is sampled from the DEM perpendicular to
the flow. For a discharge Q the water level is found by bisection so that

    Q = (1/n) A R^(2/3) S^(1/2)

where A is the wetted area, R = A / P the hydraulic radius, S the energy slope (taken as the
smoothed bed slope) and n Manning's roughness. Only the part of the section connected to the
channel is wetted. A 30 m DEM cannot see the channel below the water surface at acquisition,
so depths are approximate; what this gives reliably is the order of magnitude of flow depth,
inundation width and wave speed, which is what routing and exposure need.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.optimize import brentq

MANNING_N = 0.07  # sediment-laden mountain flood flow
MIN_SLOPE = 0.001
MAX_DEPTH_M = 120.0
MIN_STAGE_M = 0.05
FALLBACK_WIDTH_M = 60.0


@dataclass(frozen=True)
class Section:
    offsets: np.ndarray  # metres across the flow, negative = left bank
    z: np.ndarray  # bed elevation along the section
    thalweg: int  # index of the channel bottom
    slope: float  # bed slope at the station

    @property
    def spacing(self) -> float:
        return float(self.offsets[1] - self.offsets[0])


@dataclass(frozen=True)
class FlowState:
    discharge: float
    stage: float  # water surface elevation
    depth: float  # maximum depth (stage - thalweg bed)
    area: float
    top_width: float
    velocity: float
    left: float  # offset of the left water edge
    right: float  # offset of the right water edge


def sample_section(
    dem: np.ndarray,
    rowcol_of: Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]],
    centre_xy: tuple[float, float],
    direction: tuple[float, float],
    half_width: float,
    step: float,
    slope: float,
) -> Section:
    """Sample the DEM along the line through ``centre_xy`` perpendicular to ``direction``.

    ``dem`` must be free of NaN (fill it once per scenario, not per section)."""
    dx, dy = direction
    norm = np.hypot(dx, dy) or 1.0
    # Perpendicular, pointing to the left of the flow direction.
    px, py = -dy / norm, dx / norm
    offsets = np.arange(-half_width, half_width + step / 2, step)
    xs = centre_xy[0] + offsets * px
    ys = centre_xy[1] + offsets * py
    rows, cols = rowcol_of(xs, ys)
    z = ndimage.map_coordinates(dem, [rows, cols], order=1, mode="nearest")
    centre = len(offsets) // 2
    # The channel is the lowest point near the centre line (the D8 path can be a cell off).
    near = slice(max(0, centre - int(150 / step)), min(len(z), centre + int(150 / step) + 1))
    thalweg = near.start + int(np.argmin(z[near]))
    return Section(offsets=offsets, z=z.astype(np.float64), thalweg=thalweg, slope=max(slope, MIN_SLOPE))


def _wetted(section: Section, stage: float) -> tuple[float, float, float, int, int]:
    """Area, wetted perimeter and top width of the part of the section connected to the
    thalweg that lies below ``stage``; plus the edge indices."""
    z = section.z
    i = section.thalweg
    dry = z >= stage
    dry_left = np.flatnonzero(dry[:i])
    dry_right = np.flatnonzero(dry[i + 1 :])
    left = int(dry_left[-1]) + 1 if dry_left.size else 0
    right = i + int(dry_right[0]) if dry_right.size else len(z) - 1
    seg = slice(left, right + 1)
    dz = stage - z[seg]
    step = section.spacing
    area = float(np.sum(dz) * step)
    zs = z[seg]
    perimeter = float(np.sum(np.hypot(step, np.diff(zs)))) + step
    width = float((right - left + 1) * step)
    return area, perimeter, width, left, right


def discharge_at(section: Section, stage: float, n: float = MANNING_N) -> float:
    area, perimeter, _, _, _ = _wetted(section, stage)
    if area <= 0:
        return 0.0
    radius = area / perimeter
    return area * radius ** (2 / 3) * np.sqrt(section.slope) / n


def _rectangular(section: Section, discharge: float, n: float) -> FlowState:
    """Wide rectangular channel of ``FALLBACK_WIDTH_M``: Q = (1/n) B h^(5/3) S^(1/2)."""
    width = FALLBACK_WIDTH_M
    depth = (discharge * n / (width * np.sqrt(section.slope))) ** 0.6
    bed = float(section.z[section.thalweg])
    centre = float(section.offsets[section.thalweg])
    return FlowState(
        discharge=discharge,
        stage=bed + depth,
        depth=depth,
        area=width * depth,
        top_width=width,
        velocity=discharge / (width * depth),
        left=centre - width / 2,
        right=centre + width / 2,
    )


def normal_flow(section: Section, discharge: float, n: float = MANNING_N) -> FlowState:
    """Water level that conveys ``discharge`` at this section (bisection on stage)."""
    bed = float(section.z[section.thalweg])
    if discharge <= 0:
        return FlowState(0.0, bed, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    top = bed + MAX_DEPTH_M
    if discharge_at(section, bed + MIN_STAGE_M, n) >= discharge:
        # Degenerate section (e.g. along a moraine crest next to the outlet, where the ground
        # keeps falling away from the centre line): use a rectangular channel instead.
        return _rectangular(section, discharge, n)
    if discharge_at(section, top, n) <= discharge:
        stage = top  # the section cannot hold the flow; report the cap
    else:
        stage = brentq(lambda s: discharge_at(section, s, n) - discharge, bed + MIN_STAGE_M, top, xtol=0.02)
    area, _, width, left, right = _wetted(section, stage)
    velocity = discharge / area if area > 0 else 0.0
    return FlowState(
        discharge=discharge,
        stage=stage,
        depth=stage - bed,
        area=area,
        top_width=width,
        velocity=velocity,
        left=float(section.offsets[left]),
        right=float(section.offsets[right]),
    )
