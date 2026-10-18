"""Flow path of an outburst flood over a DEM.

From the lake outlet, the path follows the steepest descent (D8). Where it reaches a pit or a
flat (common in DEMs along valley floors and behind bridges), a local priority flood finds the
lowest way out of the depression and the path continues from there. This avoids filling the
whole DEM while giving the same route along the main valley.
"""

from __future__ import annotations

import heapq
import math

import numpy as np
from scipy import ndimage

NEIGHBOURS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
MAX_BREACH_CELLS = 400_000


def outlet(dem: np.ndarray, lake: np.ndarray) -> tuple[int, int]:
    """Lowest DEM cell on the one-cell ring around the lake: where water leaves it."""
    ring = ndimage.binary_dilation(lake, structure=np.ones((3, 3), bool)) & ~lake
    if not ring.any():
        raise ValueError("lake mask has no boundary")
    z = np.where(ring, np.nan_to_num(dem, nan=np.inf), np.inf)
    r, c = np.unravel_index(int(np.argmin(z)), z.shape)
    return int(r), int(c)


def _breach(
    dem: np.ndarray, start: tuple[int, int], visited: set[tuple[int, int]]
) -> list[tuple[int, int]] | None:
    """Cells from ``start`` (exclusive) to the nearest cell lower than ``start`` reachable by
    the lowest possible route; ``None`` if the search leaves the grid first (path ends there)."""
    h, w = dem.shape
    z0 = dem[start]
    heap: list[tuple[float, int, int]] = [(float(z0), start[0], start[1])]
    parent: dict[tuple[int, int], tuple[int, int]] = {}
    seen = {start}
    while heap and len(seen) < MAX_BREACH_CELLS:
        _, r, c = heapq.heappop(heap)
        for dr, dc in NEIGHBOURS:
            rr, cc = r + dr, c + dc
            if not (0 <= rr < h and 0 <= cc < w):
                return None
            nb = (rr, cc)
            if nb in seen or nb in visited:
                continue
            seen.add(nb)
            parent[nb] = (r, c)
            if dem[rr, cc] < z0:
                route = [nb]
                while route[-1] in parent and parent[route[-1]] != start:
                    route.append(parent[route[-1]])
                return route[::-1]
            heapq.heappush(heap, (float(dem[rr, cc]), rr, cc))
    return None


def trace(
    dem: np.ndarray, start: tuple[int, int], resolution: float, max_length_m: float = 250_000.0
) -> list[tuple[int, int]]:
    """Cells of the flow path from ``start`` until it leaves the grid or reaches ``max_length_m``."""
    h, w = dem.shape
    z = np.where(np.isnan(dem), -1e9, dem)  # NaN (outside DEM coverage) acts as a sink at the edge
    path = [start]
    visited = {start}
    length = 0.0
    r, c = start
    while length < max_length_m:
        best: tuple[int, int] | None = None
        best_slope = 0.0
        for dr, dc in NEIGHBOURS:
            rr, cc = r + dr, c + dc
            if not (0 <= rr < h and 0 <= cc < w):
                return path
            if (rr, cc) in visited:
                continue
            slope = (z[r, c] - z[rr, cc]) / (resolution * (math.sqrt(2) if dr and dc else 1.0))
            if slope > best_slope:
                best, best_slope = (rr, cc), slope
        steps = [best] if best is not None else _breach(z, (r, c), visited)
        if not steps:
            return path
        for cell in steps:
            pr, pc = path[-1]
            length += resolution * math.hypot(cell[0] - pr, cell[1] - pc)
            path.append(cell)
            visited.add(cell)
        r, c = path[-1]
    return path


def resample(points_xy: np.ndarray, spacing: float) -> tuple[np.ndarray, np.ndarray]:
    """Resample a polyline at a fixed spacing; returns (points, chainage in metres)."""
    seg = np.hypot(*np.diff(points_xy, axis=0).T)
    chain = np.concatenate([[0.0], np.cumsum(seg)])
    stations = np.arange(0.0, chain[-1] + 1e-9, spacing)
    x = np.interp(stations, chain, points_xy[:, 0])
    y = np.interp(stations, chain, points_xy[:, 1])
    return np.column_stack([x, y]), stations


def smooth_polyline(points_xy: np.ndarray, window: int = 5) -> np.ndarray:
    """Moving-average smoothing that keeps the end points (removes D8 zig-zags)."""
    if len(points_xy) < window + 2:
        return points_xy
    kernel = np.ones(window) / window
    out = points_xy.copy()
    for k in range(2):
        padded = np.pad(points_xy[:, k], window // 2, mode="edge")
        out[:, k] = np.convolve(padded, kernel, mode="valid")
    out[0], out[-1] = points_xy[0], points_xy[-1]
    return out
