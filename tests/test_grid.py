import numpy as np
import pytest

from moraine.grid import SNAP_M, Grid


@pytest.fixture
def grid() -> Grid:
    return Grid.from_lonlat_bbox((88.0, 27.5, 88.2, 27.7), "EPSG:32645", 30.0)


def test_bounds_snap_to_common_multiple(grid: Grid) -> None:
    minx, miny, maxx, maxy = grid.bounds
    for value in (minx, miny, maxx, maxy):
        assert value % SNAP_M == pytest.approx(0.0)


def test_nested_resolutions_share_edges(grid: Grid) -> None:
    fine = grid.with_resolution(10.0)
    assert fine.bounds == grid.bounds
    assert fine.width == grid.width * 3
    assert fine.height == grid.height * 3


def test_lonlat_roundtrip(grid: Grid) -> None:
    row, col = grid.lonlat_to_rowcol(88.1, 27.6)
    x, y = grid.rowcol_to_xy(row, col)
    lon, lat = grid.to_lonlat(np.array([x]), np.array([y]))
    assert lon[0] == pytest.approx(88.1, abs=0.001)
    assert lat[0] == pytest.approx(27.6, abs=0.001)


def test_window_for_bounds_is_clipped(grid: Grid) -> None:
    minx, miny, _maxx, _maxy = grid.bounds
    win = grid.window_for_bounds((minx - 1000, miny - 1000, minx + 300, miny + 300))
    assert win.col_off == 0
    assert win.row_off + win.height == grid.height


def test_window_grid_origin(grid: Grid) -> None:
    from rasterio.windows import Window

    sub = grid.window_grid(Window(10, 20, 5, 5))
    assert sub.rowcol_to_xy(0, 0) == grid.rowcol_to_xy(20, 10)


def test_serialisation_roundtrip(grid: Grid) -> None:
    assert Grid.from_dict(grid.to_dict()) == grid


def test_tiles_cover_grid(grid: Grid) -> None:
    covered = np.zeros(grid.shape, dtype=int)
    for win in grid.tiles(64):
        covered[win.row_off : win.row_off + win.height, win.col_off : win.col_off + win.width] += 1
    assert (covered == 1).all()
