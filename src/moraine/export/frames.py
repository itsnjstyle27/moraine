"""Time-lapse frames: one true-colour crop per lake and year, plus the year's outline as an SVG
path in the frame's coordinate space (a 1000-unit viewBox on the longer side)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from moraine.grid import Grid
from moraine.imagery.io import read_raster

FRAME_PX = 360
MIN_HALF_EXTENT_M = 1200.0
GAMMA = 1 / 1.8


@dataclass(frozen=True)
class FrameBox:
    minx: float
    miny: float
    maxx: float
    maxy: float

    @property
    def aspect(self) -> float:
        return (self.maxx - self.minx) / (self.maxy - self.miny)

    @property
    def viewbox(self) -> tuple[float, float]:
        """(width, height) of the frame in SVG units, longer side 1000."""
        return (1000.0, 1000.0 / self.aspect) if self.aspect >= 1 else (1000.0 * self.aspect, 1000.0)


def frame_box(geom: BaseGeometry) -> FrameBox:
    """Square-ish box around the lake with room for the valley around it."""
    minx, miny, maxx, maxy = geom.bounds
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    half = max(MIN_HALF_EXTENT_M, 0.9 * max(maxx - minx, maxy - miny))
    return FrameBox(cx - half, cy - half * 0.75, cx + half, cy + half * 0.75)


def display_outline(geom: BaseGeometry, radius: float = 8.0) -> BaseGeometry:
    """Outline for drawing: an opening and closing of ``radius`` metres rounds the 30 m pixel
    staircase without moving the shore. Areas are always measured from pixels, never from this."""
    if geom.is_empty:
        return geom
    smooth = (
        geom.buffer(-radius, quad_segs=4)
        .buffer(2 * radius, quad_segs=4)
        .buffer(-radius, quad_segs=4)
        .simplify(1.5)
    )
    if smooth.is_empty or abs(smooth.area - geom.area) > 0.1 * geom.area:
        return geom.simplify(1.0)  # too small to smooth without visibly changing its size
    return smooth


def svg_path(geom: BaseGeometry, box: FrameBox) -> str:
    width, height = box.viewbox

    def ring(coords: list[tuple[float, float]]) -> str:
        pts = [
            f"{(x - box.minx) / (box.maxx - box.minx) * width:.1f},{(box.maxy - y) / (box.maxy - box.miny) * height:.1f}"
            for x, y in coords
        ]
        return "M" + "L".join(pts) + "Z"

    geom = display_outline(geom)
    polys = (
        list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom] if isinstance(geom, Polygon) else []
    )
    parts = []
    for poly in polys:
        if poly.is_empty:
            continue
        parts.append(ring(list(poly.exterior.coords)))
        parts.extend(ring(list(hole.coords)) for hole in poly.interiors)
    return "".join(parts)


class CompositeCache:
    """Yearly RGB composites, read once and cropped many times."""

    def __init__(self, paths: dict[tuple[str, int], Path]) -> None:
        self.paths = paths
        self._data: dict[tuple[str, int], tuple[np.ndarray, Grid]] = {}

    def get(self, sensor: str, year: int) -> tuple[np.ndarray, Grid] | None:
        key = (sensor, year)
        if key not in self.paths or not self.paths[key].exists():
            return None
        if key not in self._data:
            data, grid = read_raster(self.paths[key])
            self._data[key] = (data, grid)
        return self._data[key]

    def clear(self) -> None:
        self._data.clear()


def crop(rgb: np.ndarray, grid: Grid, box: FrameBox) -> np.ndarray | None:
    win = grid.window_for_bounds((box.minx, box.miny, box.maxx, box.maxy))
    if win.width < 4 or win.height < 4:
        return None
    r0, c0 = int(win.row_off), int(win.col_off)
    sub = rgb[:, r0 : r0 + int(win.height), c0 : c0 + int(win.width)].astype(np.float32) / 10000.0
    if np.mean(sub[0] > 0) < 0.6:
        return None  # mostly no data (cloud gaps or outside coverage)
    return sub


def stretch_limits(sub: np.ndarray) -> tuple[float, float]:
    valid = sub[:, sub[0] > 0]
    if valid.size == 0:
        return 0.0, 0.3
    lo, hi = np.percentile(valid, [2, 98])
    return float(lo), float(max(hi, lo + 0.05))


def encode(sub: np.ndarray, limits: tuple[float, float], box: FrameBox, path: Path) -> None:
    lo, hi = limits
    img = np.clip((sub - lo) / (hi - lo), 0, 1) ** GAMMA
    img[:, sub[0] <= 0] = 0.08  # gaps in dark grey
    arr = (np.moveaxis(img, 0, -1) * 255).astype(np.uint8)
    w, h = box.viewbox
    size = (
        (FRAME_PX, max(1, round(FRAME_PX * h / w))) if w >= h else (max(1, round(FRAME_PX * w / h)), FRAME_PX)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).resize(size, Image.Resampling.LANCZOS).save(path, "WEBP", quality=78, method=5)
