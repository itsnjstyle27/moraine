import numpy as np
import pytest

from moraine.terrain import (
    cast_shadow,
    cast_shadow_coarse,
    glaciers_only,
    high_terrain_windows,
    hillshade,
    slope_aspect,
)

RES = 30.0


def plane(dzdx: float, dzdy_north: float, n: int = 20) -> np.ndarray:
    """Plane rising ``dzdx`` m per m to the east and ``dzdy_north`` m per m to the north."""
    rows, cols = np.mgrid[0:n, 0:n]
    x = cols * RES
    north = (n - 1 - rows) * RES
    return (1000 + dzdx * x + dzdy_north * north).astype(np.float32)


def test_slope_of_known_plane() -> None:
    slope, _ = slope_aspect(plane(0.5, 0.0), RES)
    assert slope[5:-5, 5:-5] == pytest.approx(np.degrees(np.arctan(0.5)), abs=0.01)


@pytest.mark.parametrize(
    ("dzdx", "dzdn", "expected"),
    [
        (0.5, 0.0, 270.0),  # rises to the east -> faces west
        (-0.5, 0.0, 90.0),  # faces east
        (0.0, 0.5, 180.0),  # rises to the north -> faces south
        (0.0, -0.5, 0.0),  # faces north
    ],
)
def test_aspect_direction(dzdx: float, dzdn: float, expected: float) -> None:
    _, aspect = slope_aspect(plane(dzdx, dzdn), RES)
    value = float(aspect[10, 10]) % 360.0
    assert min(abs(value - expected), 360 - abs(value - expected)) < 0.5


def test_hillshade_faces_sun() -> None:
    slope, aspect = slope_aspect(plane(0.0, 0.5), RES)  # faces south
    toward = hillshade(slope, aspect, sun_azimuth=180.0, sun_elevation=30.0)[10, 10]
    away = hillshade(slope, aspect, sun_azimuth=0.0, sun_elevation=30.0)[10, 10]
    assert toward > away


def test_cast_shadow_behind_a_wall() -> None:
    dem = np.full((40, 40), 1000.0, dtype=np.float32)
    dem[:, 20] = 2000.0  # north-south wall, 1 km high
    # Sun in the east, 30 degrees up: cells just west of the wall are shaded, east side is lit.
    shadow = cast_shadow(dem, RES, sun_azimuth=90.0, sun_elevation=30.0)
    assert shadow[10, 15]
    assert not shadow[10, 25]
    # Shadow length is about 1000 / tan(30) = 1732 m = 57 px, beyond the grid edge here.
    assert shadow[10, 0]


def test_coarse_shadow_matches_full_resolution() -> None:
    rng = np.random.default_rng(0)
    from scipy import ndimage

    dem = ndimage.gaussian_filter(rng.normal(0, 1, (120, 120)), 6) * 4000 + 4000
    full = cast_shadow(dem.astype(np.float32), RES, 140.0, 35.0)
    coarse = cast_shadow_coarse(dem.astype(np.float32), RES, 140.0, 35.0)
    assert coarse.shape == full.shape
    assert np.mean(coarse == full) > 0.95


def test_glaciers_only_drops_small_snow_patches() -> None:
    ice = np.zeros((100, 100), bool)
    ice[0:40, 0:40] = True  # 1600 px x 900 m2 = 1.44 km2: a glacier
    ice[70:75, 70:75] = True  # 25 px = 0.0225 km2: a snow patch
    kept = glaciers_only(ice, 900.0, min_km2=0.5)
    assert kept[10, 10]
    assert not kept[72, 72]


def test_no_shadow_on_flat_terrain() -> None:
    dem = np.full((30, 30), 500.0, dtype=np.float32)
    assert not cast_shadow(dem, RES, 135.0, 20.0).any()


def test_high_terrain_windows() -> None:
    dem = np.zeros((512, 512), dtype=np.float32)
    dem[300:310, 300:310] = 5000
    windows = high_terrain_windows(dem, 3000, block=256)
    assert windows is not None and len(windows) == 1
    assert (windows[0].row_off, windows[0].col_off) == (256, 256)


def test_high_terrain_windows_merge_rows_and_full_read() -> None:
    dem = np.zeros((256, 1024), dtype=np.float32)
    dem[10, 0:600] = 5000  # spans the first three blocks of the only row
    windows = high_terrain_windows(dem, 3000, block=256, full_read_share=0.9)
    assert windows is not None and len(windows) == 1
    assert (windows[0].col_off, windows[0].width) == (0, 768)
    assert high_terrain_windows(dem, 3000, block=256, full_read_share=0.5) is None
