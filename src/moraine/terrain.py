"""Terrain products from the Copernicus GLO-30 DEM: elevation, slope, aspect, hillshade and
cast shadows for a given sun position.

Shadows matter because a shaded slope is dark in every band, which pushes water indices
toward "water". Masking cast shadows per scene removes the most common false positive in
mountain lake mapping.
"""

from __future__ import annotations

import math

import numpy as np
import pystac_client
from rasterio.enums import Resampling
from rasterio.windows import Window
from scipy import ndimage

from moraine.grid import Grid
from moraine.imagery.io import read_onto_grid, read_raster, write_raster
from moraine.imagery.stac import STAC_URL
from moraine.log import get_logger
from moraine.paths import RegionPaths

log = get_logger(__name__)

DEM_COLLECTION = "cop-dem-glo-30"
DEM_NODATA = -32767.0


def load_dem(grid: Grid, client: pystac_client.Client | None = None) -> np.ndarray:
    """Copernicus DEM mosaicked and resampled (bilinear) onto ``grid``, in metres."""
    client = client or pystac_client.Client.open(STAC_URL)
    items = list(client.search(collections=[DEM_COLLECTION], bbox=grid.lonlat_bounds()).items())
    if not items:
        raise RuntimeError("no DEM tiles intersect the grid")
    dem = np.full(grid.shape, np.nan, dtype=np.float32)
    for item in items:
        tile = read_onto_grid(
            item.assets["data"].href, grid, resampling=Resampling.bilinear, nodata=DEM_NODATA, namespace="dem"
        ).astype(np.float32)
        valid = (tile != DEM_NODATA) & np.isnan(dem)
        dem[valid] = tile[valid]
    return dem


def cached_dem(paths: RegionPaths, grid: Grid, name: str = "dem") -> np.ndarray:
    path = paths.terrain / f"{name}_{grid.key()}.tif"
    if path.exists():
        data, _ = read_raster(path)
        return data.astype(np.float32)
    dem = load_dem(grid)
    write_raster(path, dem, grid, nodata=np.nan)
    return dem


WORLDCOVER_COLLECTION = "esa-worldcover"
WORLDCOVER_SNOW_ICE = 70


def load_ice(grid: Grid, client: pystac_client.Client | None = None) -> np.ndarray:
    """Permanent snow and ice (ESA WorldCover 2021, class 70) on ``grid``: the glacier proxy."""
    client = client or pystac_client.Client.open(STAC_URL)
    items = list(
        client.search(
            collections=[WORLDCOVER_COLLECTION],
            bbox=grid.lonlat_bounds(),
            query={"esa_worldcover:product_version": {"eq": "2.0.0"}},
        ).items()
    )
    ice = np.zeros(grid.shape, dtype=bool)
    for item in items:
        # Mode resampling keeps the dominant class of each 30 m cell.
        tile = read_onto_grid(
            item.assets["map"].href, grid, resampling=Resampling.mode, nodata=0, namespace="worldcover"
        )
        ice |= tile == WORLDCOVER_SNOW_ICE
    return ice


MIN_GLACIER_KM2 = 0.5


def glaciers_only(ice: np.ndarray, pixel_area_m2: float, min_km2: float = MIN_GLACIER_KM2) -> np.ndarray:
    """Keep connected snow-and-ice bodies of at least ``min_km2``: glaciers, not the small
    perennial snow patches that sit next to almost every high lake."""
    labels, n = ndimage.label(ice, structure=np.ones((3, 3), bool))
    if n == 0:
        return ice
    sizes = ndimage.sum_labels(ice, labels, np.arange(1, n + 1)) * pixel_area_m2 / 1e6
    keep = np.concatenate([[False], sizes >= min_km2])
    return keep[labels]


def cached_ice(paths: RegionPaths, grid: Grid) -> np.ndarray:
    """Glacier ice (large WorldCover snow-and-ice bodies) on ``grid``, cached."""
    path = paths.terrain / f"glaciers{int(MIN_GLACIER_KM2 * 10):02d}_{grid.key()}.tif"
    if path.exists():
        data, _ = read_raster(path)
        return data.astype(bool)
    ice = glaciers_only(load_ice(grid), grid.pixel_area_m2)
    write_raster(path, ice.astype(np.uint8), grid, nodata=None)
    return ice


def slope_aspect(dem: np.ndarray, resolution: float) -> tuple[np.ndarray, np.ndarray]:
    """Slope (degrees) and aspect (degrees clockwise from north, direction the slope faces).

    Horn's 3x3 finite differences; edges use replicated values.
    """
    z = np.pad(dem.astype(np.float64), 1, mode="edge")
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * resolution)  # eastward gradient
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * resolution)  # southward gradient (rows grow south)
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    # Downslope direction: toward decreasing z. North component = dzdy (since dz/dsouth = dzdy).
    aspect = (np.degrees(np.arctan2(-dzdx, dzdy)) + 360.0) % 360.0
    return slope.astype(np.float32), aspect.astype(np.float32)


def hillshade(slope: np.ndarray, aspect: np.ndarray, sun_azimuth: float, sun_elevation: float) -> np.ndarray:
    """Cosine of the incidence angle (0 = facing away from the sun, 1 = facing it)."""
    zenith = math.radians(90.0 - sun_elevation)
    az = math.radians(sun_azimuth)
    s = np.radians(slope)
    asp = np.radians(aspect)
    cos_i = math.cos(zenith) * np.cos(s) + math.sin(zenith) * np.sin(s) * np.cos(az - asp)
    return np.clip(cos_i, 0.0, 1.0).astype(np.float32)


def cast_shadow(dem: np.ndarray, resolution: float, sun_azimuth: float, sun_elevation: float) -> np.ndarray:
    """True where terrain between the pixel and the sun blocks direct sunlight.

    March from every pixel toward the sun one pixel at a time and compare the terrain along the
    ray with the height of the sun line. Vectorised over the whole grid per step; the number of
    steps is bounded by the relief of the grid.
    """
    z = np.where(np.isnan(dem), -np.inf, dem).astype(np.float32)
    tan_el = math.tan(math.radians(max(sun_elevation, 1.0)))
    relief = float(np.nanmax(dem) - np.nanmin(dem))
    max_steps = min(int(relief / (resolution * tan_el)) + 1, max(dem.shape))
    dcol = math.sin(math.radians(sun_azimuth))
    drow = -math.cos(math.radians(sun_azimuth))
    height, width = z.shape
    shadow = np.zeros(z.shape, dtype=bool)
    last = (0, 0)
    for k in range(1, max_steps + 1):
        dr, dc = round(k * drow), round(k * dcol)
        if (dr, dc) == last:
            continue
        last = (dr, dc)
        rise = math.hypot(dr, dc) * resolution * tan_el
        # blocker[r, c] = z[r + dr, c + dc] where inside the grid
        src_r0, src_r1 = max(0, dr), min(height, height + dr)
        src_c0, src_c1 = max(0, dc), min(width, width + dc)
        if src_r0 >= src_r1 or src_c0 >= src_c1:
            break
        dst = (slice(src_r0 - dr, src_r1 - dr), slice(src_c0 - dc, src_c1 - dc))
        blocker = z[src_r0:src_r1, src_c0:src_c1]
        shadow[dst] |= blocker > z[dst] + rise
    return shadow


def cast_shadow_coarse(
    dem: np.ndarray, resolution: float, sun_azimuth: float, sun_elevation: float, factor: int = 2
) -> np.ndarray:
    """``cast_shadow`` on a DEM averaged over ``factor`` x ``factor`` blocks, upsampled back.

    About ``factor**3`` times cheaper (fewer pixels and fewer ray steps). Shadow edges move by
    at most one coarse pixel, which the one-pixel shadow buffer in the features absorbs.
    """
    if factor <= 1:
        return cast_shadow(dem, resolution, sun_azimuth, sun_elevation)
    h, w = dem.shape
    ph, pw = (-h) % factor, (-w) % factor
    padded = np.pad(dem, ((0, ph), (0, pw)), mode="edge")
    coarse = padded.reshape(padded.shape[0] // factor, factor, padded.shape[1] // factor, factor)
    coarse = np.nanmean(coarse, axis=(1, 3)).astype(np.float32)
    shadow = cast_shadow(coarse, resolution * factor, sun_azimuth, sun_elevation)
    return np.repeat(np.repeat(shadow, factor, axis=0), factor, axis=1)[:h, :w]


def high_terrain_windows(
    dem: np.ndarray, min_elevation: float, block: int = 256, full_read_share: float = 0.8
) -> list[Window] | None:
    """Parts of the grid with terrain at or above ``min_elevation``; ``None`` means "read it all".

    Each window costs separate HTTP round trips, so adjacent blocks in a row are merged into one
    strip, and when the high terrain covers most of the grid a single full read is cheaper.
    """
    height, width = dem.shape
    windows = []
    blocks = high = 0
    for row in range(0, height, block):
        run_start = None
        for col in range(0, width + block, block):
            inside = col < width and bool(np.any(dem[row : row + block, col : col + block] >= min_elevation))
            if col < width:
                blocks += 1
                high += inside
            if inside and run_start is None:
                run_start = col
            elif not inside and run_start is not None:
                windows.append(Window(run_start, row, min(col, width) - run_start, min(block, height - row)))
                run_start = None
    if blocks and high / blocks >= full_read_share:
        return None
    return windows
