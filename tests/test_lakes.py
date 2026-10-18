import numpy as np

from moraine.config import load_region
from moraine.pipeline.lakes import clean_components, glims_id


def test_glims_id_format() -> None:
    assert glims_id(88.1941, 27.9123) == "G088194E27912N"


def test_clean_components_filters_small_steep_low_and_rivers() -> None:
    region = load_region("sikkim")
    shape = (120, 120)
    dem = np.full(shape, 5000.0, dtype=np.float32)
    slope = np.zeros(shape, dtype=np.float32)
    mask = np.zeros(shape, dtype=bool)

    mask[10:20, 10:20] = True  # good lake: 100 px = 90 000 m2
    mask[40:42, 40:42] = True  # too small: 4 px
    mask[60:70, 10:20] = True  # too low
    dem[60:70, 10:20] = 2000
    mask[80:90, 10:20] = True  # too steep
    slope[80:90, 10:20] = 35
    mask[100, 5:115] = True  # river: 110 px long, 1 px wide
    mask[101, 5:115] = True

    kept = clean_components(mask, region, dem, slope, pixel_area=900.0)
    assert kept[15, 15]
    assert not kept[41, 41]
    assert not kept[65, 15]
    assert not kept[85, 15]
    assert not kept[100, 50]
