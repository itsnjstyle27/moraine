"""Read cloud-optimised GeoTIFFs onto a region grid, with retries and a local cache.

Only the blocks that overlap the grid are fetched (HTTP range requests through GDAL), and
every read is cached as a compressed GeoTIFF keyed by asset and grid, so reruns are local.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np
import planetary_computer
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

from moraine.grid import Grid
from moraine.log import get_logger
from moraine.paths import cache_dir

log = get_logger(__name__)

GDAL_ENV: dict[str, str | int | bool] = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    "GDAL_HTTP_MULTIRANGE": True,
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": True,
    "GDAL_HTTP_MAX_RETRY": 4,
    "GDAL_HTTP_RETRY_DELAY": 2,
    # Without these a stalled connection blocks a read forever.
    "GDAL_HTTP_CONNECTTIMEOUT": 20,
    "GDAL_HTTP_TIMEOUT": 90,
    "VSI_CACHE": True,
    "VSI_CACHE_SIZE": 64 * 1024 * 1024,
    "GDAL_CACHEMAX": 512,
    "GDAL_NUM_THREADS": "ALL_CPUS",
}

RETRIES = 4


def _cache_path(
    href: str, grid: Grid, resampling: Resampling, namespace: str, windows_key: str, overview: int | None
) -> Path:
    base = href.split("?", 1)[0]
    ovr = "" if overview is None else f"|ovr{overview}"
    digest = hashlib.sha1(f"{base}|{grid.key()}|{resampling.name}|{windows_key}{ovr}".encode()).hexdigest()[
        :16
    ]
    name = Path(base).stem
    return cache_dir(namespace) / digest[:2] / f"{name}_{digest}.tif"


def windows_key(windows: list[Window] | None) -> str:
    if windows is None:
        return "all"
    text = ";".join(f"{w.col_off},{w.row_off},{w.width},{w.height}" for w in windows)
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def read_onto_grid(
    href: str,
    grid: Grid,
    *,
    resampling: Resampling = Resampling.nearest,
    nodata: float = 0,
    windows: list[Window] | None = None,
    overview_level: int | None = None,
    cache: bool = True,
    sign: bool = True,
    namespace: str = "assets",
) -> np.ndarray:
    """Read band 1 of ``href`` resampled onto ``grid``. Pixels outside the source are ``nodata``.

    With ``windows``, only those parts of the grid are fetched; the rest stays ``nodata``. Used
    to skip terrain that is too low to hold glacial lakes. ``overview_level`` reads a COG
    overview instead of full resolution (0 is the first overview, typically half resolution).
    """
    path = _cache_path(href, grid, resampling, namespace, windows_key(windows), overview_level)
    if cache and path.exists():
        with rasterio.open(path) as src:
            return src.read(1)

    url = planetary_computer.sign(href) if sign else href
    delay = 2.0
    for attempt in range(1, RETRIES + 1):
        try:
            open_kwargs = {} if overview_level is None else {"overview_level": overview_level}
            with rasterio.Env(**GDAL_ENV), rasterio.open(url, **open_kwargs) as src:
                src_nodata = src.nodata if src.nodata is not None else nodata
                with WarpedVRT(
                    src,
                    crs=grid.crs,
                    transform=grid.transform,
                    width=grid.width,
                    height=grid.height,
                    resampling=resampling,
                    src_nodata=src_nodata,
                    nodata=nodata,
                ) as vrt:
                    if windows is None:
                        data = vrt.read(1)
                    else:
                        data = np.full(grid.shape, nodata, dtype=vrt.dtypes[0])
                        for win in windows:
                            r0, c0 = int(win.row_off), int(win.col_off)
                            data[r0 : r0 + int(win.height), c0 : c0 + int(win.width)] = vrt.read(
                                1, window=win
                            )
            break
        except RasterioIOError as exc:
            if attempt == RETRIES:
                raise
            log.warning(
                "Read of %s failed (%s), retry %d/%d in %.0fs",
                Path(href.split("?")[0]).name,
                str(exc)[:80],
                attempt,
                RETRIES - 1,
                delay,
            )
            time.sleep(delay)
            delay *= 2
            # GDAL caches failed /vsicurl/ responses per URL; a throwaway parameter bypasses it.
            url = (
                (planetary_computer.sign(href) if sign else href)
                + ("&" if "?" in href or sign else "?")
                + f"moraine_retry={attempt}"
            )

    if cache:
        write_raster(path, data, grid, nodata=nodata)
    return data


def write_raster(path: Path, data: np.ndarray, grid: Grid, *, nodata: float | None = None) -> None:
    """Write a single-band (H, W) or multi-band (B, H, W) array as a compressed GeoTIFF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = data if data.ndim == 3 else data[np.newaxis]
    profile = {
        "driver": "GTiff",
        "width": grid.width,
        "height": grid.height,
        "count": arr.shape[0],
        "dtype": arr.dtype.name if arr.dtype != np.bool_ else "uint8",
        "crs": grid.crs,
        "transform": grid.transform,
        "compress": "deflate",
        "predictor": 2 if np.issubdtype(arr.dtype, np.integer) or arr.dtype == np.bool_ else 3,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "nodata": nodata,
    }
    if grid.width < 256 or grid.height < 256:
        profile.update(tiled=False)
        profile.pop("blockxsize")
        profile.pop("blockysize")
    tmp = path.with_suffix(".part.tif")
    with rasterio.open(tmp, "w", **profile) as dst:
        dst.write(arr.astype(np.uint8) if arr.dtype == np.bool_ else arr)
    tmp.replace(path)


def read_raster(path: Path) -> tuple[np.ndarray, Grid]:
    with rasterio.open(path) as src:
        data = src.read()
        grid = Grid(crs=src.crs.to_string(), transform=src.transform, width=src.width, height=src.height)
    return (data[0] if data.shape[0] == 1 else data), grid
