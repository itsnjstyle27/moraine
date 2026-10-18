import numpy as np
import pytest

from moraine.config import SceneSettings
from moraine.imagery.acquire import select
from moraine.imagery.sensors import LANDSAT, SENTINEL2, open_water_like, water_like
from moraine.imagery.stac import Acquisition


def test_landsat_scaling_and_fill() -> None:
    dn = np.array([0, 7273, 43636], dtype=np.uint16)
    refl = LANDSAT.reflectance("green", dn, {})
    assert np.isnan(refl[0])
    assert refl[1] == pytest.approx(0.0, abs=1e-3)
    assert refl[2] == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize(("baseline", "expected"), [("03.01", 0.2), ("05.09", 0.1)])
def test_sentinel2_offset_after_baseline_4(baseline: str, expected: float) -> None:
    refl = SENTINEL2.reflectance(
        "green", np.array([2000], dtype=np.uint16), {"s2:processing_baseline": baseline}
    )
    assert refl[0] == pytest.approx(expected)


def test_landsat_qa_masks() -> None:
    clear, cloud, shadow, snow, fill, dilated = 1 << 6, 1 << 3, 1 << 4, 1 << 5, 0, (1 << 6) | (1 << 1)
    qa = np.array([clear, cloud, shadow, snow, fill, dilated], dtype=np.uint16)
    assert LANDSAT.obscured(qa).tolist() == [False, True, True, False, True, False]
    assert LANDSAT.unusable(qa).tolist() == [False, True, True, True, True, False]
    assert LANDSAT.cloud(qa).tolist() == [False, True, False, False, False, False]


def test_water_like_separates_turbid_water_from_cloud_and_snow() -> None:
    #                turbid water  cloud  snow   rock
    bands = {
        "green": np.array([0.14, 0.45, 0.80, 0.15]),
        "nir": np.array([0.08, 0.45, 0.70, 0.22]),
        "swir1": np.array([0.03, 0.35, 0.05, 0.28]),
    }
    assert water_like(bands).tolist() == [True, False, False, False]


def test_cloud_shadow_flag_is_separate_and_needs_open_water() -> None:
    shadow = np.array([1 << 4], dtype=np.uint16)
    assert LANDSAT.cloud_shadow(shadow).tolist() == [True]
    assert not LANDSAT.hard_obscured(shadow)[0]
    assert SENTINEL2.cloud_shadow(np.array([3])).tolist() == [True]
    # Shadowed snow: dark in NIR, but NDWI stays low, so the flag is not overruled.
    shadowed_snow = {"green": np.array([0.10]), "nir": np.array([0.08]), "swir1": np.array([0.01])}
    open_water = {"green": np.array([0.20]), "nir": np.array([0.04]), "swir1": np.array([0.01])}
    assert water_like(shadowed_snow)[0] and not open_water_like(shadowed_snow)[0]
    assert open_water_like(open_water)[0]


def test_sentinel2_scl_masks() -> None:
    scl = np.array([4, 6, 8, 9, 3, 11, 0], dtype=np.uint8)
    assert SENTINEL2.obscured(scl).tolist() == [False, False, True, True, True, False, True]
    assert SENTINEL2.snow(scl).tolist() == [False, False, False, False, False, True, False]


def _acq(name: str, platform: str = "landsat-8", date: str = "2020-10-01", clear: float = 1.0) -> Acquisition:
    return Acquisition(
        id=name,
        sensor="landsat",
        platform=platform,
        date=date,
        tiles=[],
        sun_azimuth=150,
        sun_elevation=40,
        scene_cloud=0,
        clear_in_footprint=clear,
    )


def test_greedy_selection_prefers_new_coverage() -> None:
    west = np.zeros((10, 10), bool)
    west[:, :5] = True
    east = ~west
    acqs = [_acq("w1"), _acq("w2"), _acq("e1")]
    masks = {"w1": west, "w2": west, "e1": east}
    settings = SceneSettings(target_looks=1, max_scenes_per_year=3)
    chosen = select(acqs, masks, settings)
    # After one western pass, the eastern pass adds more than a second western pass.
    assert {a.id for a in chosen} == {"w1", "e1"} or {a.id for a in chosen} == {"w2", "e1"}


def test_selection_discounts_slc_off_and_drops_cloudy() -> None:
    full = np.ones((10, 10), bool)
    acqs = [
        _acq("l7", platform="landsat-7", date="2010-10-01"),
        _acq("l5", platform="landsat-5", date="2010-10-05"),
        _acq("cloudy", clear=0.1),
    ]
    masks = {"l7": full, "l5": full, "cloudy": full}
    chosen = select(acqs, masks, SceneSettings(target_looks=1, max_scenes_per_year=1))
    assert [a.id for a in chosen] == ["l5"]
