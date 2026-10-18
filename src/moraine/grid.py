"""A georeferenced pixel grid that every raster in a region is resampled onto.

All rasters for a region share one projected CRS and nested grids: the bounds are snapped to
multiples of 60 m, so 10 m, 20 m and 30 m grids over the same area line up pixel edge to pixel
edge. That keeps Landsat and Sentinel-2 products directly comparable.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
from pyproj import CRS, Transformer
from rasterio.transform import Affine, from_origin
from rasterio.windows import Window

SNAP_M = 60.0


@dataclass(frozen=True)
class Grid:
    crs: str
    transform: Affine
    width: int
    height: int

    # -- construction -------------------------------------------------------------------------

    @classmethod
    def from_bounds(cls, bounds: tuple[float, float, float, float], crs: str, resolution: float) -> Grid:
        """Grid covering projected ``bounds`` (minx, miny, maxx, maxy), snapped outward."""
        minx, miny, maxx, maxy = bounds
        minx = math.floor(minx / SNAP_M) * SNAP_M
        miny = math.floor(miny / SNAP_M) * SNAP_M
        maxx = math.ceil(maxx / SNAP_M) * SNAP_M
        maxy = math.ceil(maxy / SNAP_M) * SNAP_M
        width = round((maxx - minx) / resolution)
        height = round((maxy - miny) / resolution)
        return cls(
            crs=crs, transform=from_origin(minx, maxy, resolution, resolution), width=width, height=height
        )

    @classmethod
    def from_lonlat_bbox(cls, bbox: tuple[float, float, float, float], crs: str, resolution: float) -> Grid:
        """Grid covering a WGS84 bbox (west, south, east, north) in the target CRS."""
        to_proj = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        west, south, east, north = bbox
        # Sample the bbox edges densely: a lon/lat box is curved in UTM.
        lons = np.concatenate(
            [np.linspace(west, east, 50), np.full(50, east), np.linspace(east, west, 50), np.full(50, west)]
        )
        lats = np.concatenate(
            [
                np.full(50, south),
                np.linspace(south, north, 50),
                np.full(50, north),
                np.linspace(north, south, 50),
            ]
        )
        xs, ys = to_proj.transform(lons, lats)
        return cls.from_bounds(
            (float(np.min(xs)), float(np.min(ys)), float(np.max(xs)), float(np.max(ys))), crs, resolution
        )

    # -- properties ---------------------------------------------------------------------------

    @property
    def resolution(self) -> float:
        return float(self.transform.a)

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        minx = self.transform.c
        maxy = self.transform.f
        return (minx, maxy - self.height * self.resolution, minx + self.width * self.resolution, maxy)

    @property
    def pixel_area_m2(self) -> float:
        return self.resolution * self.resolution

    def lonlat_bounds(self) -> tuple[float, float, float, float]:
        to_ll = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        minx, miny, maxx, maxy = self.bounds
        xs = np.array([minx, maxx, maxx, minx])
        ys = np.array([miny, miny, maxy, maxy])
        lons, lats = to_ll.transform(xs, ys)
        return (float(lons.min()), float(lats.min()), float(lons.max()), float(lats.max()))

    # -- derived grids ------------------------------------------------------------------------

    def with_resolution(self, resolution: float) -> Grid:
        return Grid.from_bounds(self.bounds, self.crs, resolution)

    def window_grid(self, window: Window) -> Grid:
        col_off, row_off = int(window.col_off), int(window.row_off)
        transform = self.transform @ Affine.translation(col_off, row_off)
        return Grid(crs=self.crs, transform=transform, width=int(window.width), height=int(window.height))

    def window_for_bounds(self, bounds: tuple[float, float, float, float], pad: int = 0) -> Window:
        """Pixel window (clipped to the grid) that covers projected ``bounds``."""
        minx, miny, maxx, maxy = bounds
        inv = ~self.transform
        c0, r0 = inv @ (minx, maxy)
        c1, r1 = inv @ (maxx, miny)
        col0 = max(0, math.floor(c0) - pad)
        row0 = max(0, math.floor(r0) - pad)
        col1 = min(self.width, math.ceil(c1) + pad)
        row1 = min(self.height, math.ceil(r1) + pad)
        return Window(col0, row0, max(0, col1 - col0), max(0, row1 - row0))

    def tiles(self, size: int) -> Iterator[Window]:
        for row in range(0, self.height, size):
            for col in range(0, self.width, size):
                yield Window(col, row, min(size, self.width - col), min(size, self.height - row))

    # -- coordinates --------------------------------------------------------------------------

    def xy_to_rowcol(self, x: float, y: float) -> tuple[int, int]:
        col, row = ~self.transform @ (x, y)
        return math.floor(row), math.floor(col)

    def rowcol_to_xy(self, row: float, col: float) -> tuple[float, float]:
        """Projected coordinates of a pixel centre."""
        x, y = self.transform @ (col + 0.5, row + 0.5)
        return float(x), float(y)

    def lonlat_to_rowcol(self, lon: float, lat: float) -> tuple[int, int]:
        x, y = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True).transform(lon, lat)
        return self.xy_to_rowcol(x, y)

    def to_lonlat(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lon, lat = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True).transform(x, y)
        return np.asarray(lon), np.asarray(lat)

    def utm_crs(self) -> CRS:
        return CRS.from_user_input(self.crs)

    # -- serialisation ------------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "crs": self.crs,
            "transform": list(self.transform)[:6],
            "width": self.width,
            "height": self.height,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Grid:
        return cls(
            crs=data["crs"], transform=Affine(*data["transform"]), width=data["width"], height=data["height"]
        )

    def key(self) -> str:
        """Short stable identifier used in cache file names."""
        minx, _miny, _, maxy = self.bounds
        return f"{self.crs.replace(':', '')}_{int(minx)}_{int(maxy)}_{self.width}x{self.height}_{int(self.resolution)}m"
