"""Turn acquisitions into arrays on the region grid: QA screening, selection and band reads."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.windows import Window

from moraine.config import SceneSettings
from moraine.grid import Grid
from moraine.imagery.io import read_onto_grid
from moraine.imagery.sensors import BANDS, SENSORS, Sensor, open_water_like, water_like
from moraine.imagery.stac import Acquisition
from moraine.log import get_logger

log = get_logger(__name__)

SCREEN_RESOLUTION = 300.0
SLC_OFF_PENALTY = 0.15
READ_THREADS = 8


@dataclass
class Observation:
    """Reflectance bands and quality flags of one acquisition on the region grid."""

    acquisition: Acquisition
    bands: dict[str, np.ndarray]  # float32 reflectance, NaN outside coverage
    unusable: np.ndarray  # bool: cloud, cloud shadow, snow, saturation or no data
    snow: np.ndarray  # bool
    lifted: np.ndarray  # bool: cloud/snow flags overruled by the spectral water test

    @property
    def covered(self) -> np.ndarray:
        return ~np.isnan(self.bands["green"])


def _read_qa(sensor: Sensor, acq: Acquisition, grid: Grid, windows: list[Window] | None) -> np.ndarray:
    """QA mosaicked over the acquisition's tiles. 0 means no data for both sensors."""
    qa = np.zeros(grid.shape, dtype=np.uint16)
    for tile in acq.tiles:
        part = read_qa_tile(sensor, tile.assets[sensor.qa_asset], grid, windows)
        fill = (qa == 0) & (part != 0)
        qa[fill] = part[fill]
    return qa


def read_qa_tile(sensor: Sensor, href: str, grid: Grid, windows: list[Window] | None) -> np.ndarray:
    namespace = "qa_screen" if grid.resolution >= SCREEN_RESOLUTION else "assets"
    # Landsat QA fill pixels have bit 0 set (value 1); treat them as no data like Sentinel-2's 0.
    data = read_onto_grid(
        href, grid, resampling=Resampling.nearest, windows=windows, namespace=namespace
    ).astype(np.uint16)
    if sensor.name == "landsat":
        data[(data & 1) != 0] = 0
    return data


def screen(acq: Acquisition, grid: Grid, interest: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coverage and clear-pixel masks of an acquisition over the area of interest, on the coarse
    screening grid. Cheap: GDAL reads the COG overviews."""
    sensor = SENSORS[acq.sensor]
    coarse = grid.with_resolution(SCREEN_RESOLUTION)
    if interest.shape != coarse.shape:
        raise ValueError("interest mask must be on the screening grid")
    qa = _read_qa(sensor, acq, coarse, None)
    covered = (qa != 0) & interest
    # Snow counts as seen here: glaciers are snow every year and would otherwise look like cloud.
    clear = covered & ~sensor.obscured(qa)
    return covered, clear


def screen_many(
    acquisitions: list[Acquisition], grid: Grid, interest: np.ndarray, threads: int = 8
) -> dict[str, np.ndarray]:
    """Screen acquisitions in parallel; fills in ``usable_fraction`` and ``clear_in_footprint``."""

    def work(acq: Acquisition) -> tuple[Acquisition, np.ndarray, np.ndarray] | None:
        try:
            return (acq, *screen(acq, grid, interest))
        except RasterioIOError as exc:
            log.warning("Skipping %s: QA unreadable (%s)", acq.id, str(exc)[:120])
            acq.notes.append("qa-unreadable")
            return None

    clear_masks = {}
    with ThreadPoolExecutor(max_workers=threads) as pool:
        for result in pool.map(work, acquisitions):
            if result is None:
                continue
            acq, covered, clear = result
            acq.usable_fraction = int(np.count_nonzero(clear)) / max(1, int(np.count_nonzero(interest)))
            acq.clear_in_footprint = (
                int(np.count_nonzero(clear)) / int(np.count_nonzero(covered)) if covered.any() else 0.0
            )
            clear_masks[acq.id] = clear
    return clear_masks


def select(
    acquisitions: list[Acquisition], clear_masks: dict[str, np.ndarray], settings: SceneSettings
) -> list[Acquisition]:
    """Greedy selection: keep adding the acquisition that gives the most clear looks to pixels
    that still have fewer than ``target_looks``, until nothing adds enough or the cap is hit.

    A single Landsat pass covers only part of the region, so ranking whole acquisitions by clear
    share would discard useful partial passes; the greedy cover uses them where they help.
    Landsat 7 after the 2003 scan-line failure counts at a discount.
    """
    candidates = [
        a
        for a in acquisitions
        if a.id in clear_masks and (a.clear_in_footprint or 0.0) >= settings.min_clear_in_footprint
    ]
    if not candidates:
        return []
    shape = clear_masks[candidates[0].id].shape
    looks = np.zeros(shape, dtype=np.int16)
    min_gain = max(1, int(settings.min_gain_fraction * shape[0] * shape[1]))
    chosen: list[Acquisition] = []
    while candidates and len(chosen) < settings.max_scenes_per_year:
        need = looks < settings.target_looks
        gains = []
        for acq in candidates:
            gain = float(np.sum(clear_masks[acq.id] & need))
            if acq.slc_off:
                gain *= 1.0 - SLC_OFF_PENALTY
            gains.append(gain)
        best = int(np.argmax(gains))
        if gains[best] < min_gain:
            break
        acq = candidates.pop(best)
        acq.score = gains[best]
        looks += clear_masks[acq.id]
        chosen.append(acq)
    return sorted(chosen, key=lambda a: a.date)


def read_observation(acq: Acquisition, grid: Grid, windows: list[Window] | None = None) -> Observation:
    """Read the six reflective bands and QA of an acquisition onto ``grid``."""
    sensor = SENSORS[acq.sensor]
    if sensor.name == "landsat":
        resampling = Resampling.nearest  # same 30 m grid: no resampling needed
    elif grid.resolution > sensor.native_resolution:
        resampling = Resampling.average
    else:
        resampling = Resampling.bilinear

    # Every (tile, asset) read is independent, so fetch them all concurrently.
    with ThreadPoolExecutor(max_workers=READ_THREADS) as pool:
        futures = {}
        for ti, tile in enumerate(acq.tiles):
            futures[(ti, "qa")] = pool.submit(
                read_qa_tile, sensor, tile.assets[sensor.qa_asset], grid, windows
            )
            for name in BANDS:
                href = tile.assets[sensor.assets[name]]
                # Read a half-resolution overview when it is still at least as fine as the grid
                # (Sentinel-2 10 m bands onto a 30 m grid): a quarter of the bytes, same result.
                overview = 0 if sensor.resolution_of(name) * 2 <= grid.resolution else None
                futures[(ti, name)] = pool.submit(
                    read_onto_grid,
                    href,
                    grid,
                    resampling=resampling,
                    windows=windows,
                    overview_level=overview,
                )
        raw = {key: future.result() for key, future in futures.items()}

    # Mosaic by QA so that bands and flags of a pixel always come from the same tile.
    qa = np.zeros(grid.shape, dtype=np.uint16)
    results = {name: np.full(grid.shape, np.nan, dtype=np.float32) for name in BANDS}
    for ti, tile in enumerate(acq.tiles):
        tile_qa = raw.pop((ti, "qa"))
        take = (qa == 0) & (tile_qa != 0)
        qa[take] = tile_qa[take]
        for name in BANDS:
            refl = sensor.reflectance(name, raw.pop((ti, name)), tile.properties)
            results[name][take] = refl[take]

    # Sensor masks call bright glacial water "cloud" or "snow"; the spectral water test lifts
    # those flags (never no-data, saturation or cloud shadow).
    lifted = (
        ((sensor.cloud(qa) | sensor.snow(qa)) & water_like(results))
        | (sensor.cloud_shadow(qa) & open_water_like(results))
    ) & ~sensor.hard_obscured(qa)
    unusable = (qa == 0) | (sensor.unusable(qa) & ~lifted)
    for arr in results.values():
        unusable |= np.isnan(arr)
    return Observation(
        acquisition=acq, bands=results, unusable=unusable, snow=sensor.snow(qa) & ~lifted, lifted=lifted
    )
