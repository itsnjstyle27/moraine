import numpy as np

from moraine.pipeline.replay import scar_change


def composite(
    nir: float, red: float, green: float, blue: float, swir1: float, n: int = 4
) -> dict[str, np.ndarray]:
    return {
        b: np.full(n, v, dtype=np.float32)
        for b, v in zip(("nir", "red", "green", "blue", "swir1"), (nir, red, green, blue, swir1), strict=True)
    }


VEGETATED = composite(nir=0.35, red=0.05, green=0.08, blue=0.05, swir1=0.18)
STRIPPED = composite(nir=0.20, red=0.18, green=0.17, blue=0.15, swir1=0.25)  # bare, bright sediment


def test_flood_scar_found_without_control() -> None:
    assert scar_change(VEGETATED, STRIPPED).all()


def test_seasonal_change_removed_by_control_year() -> None:
    # The same drying happened over the same weeks of the control year: not a flood scar.
    assert not scar_change(VEGETATED, STRIPPED, VEGETATED, STRIPPED).any()


def test_scar_kept_when_control_year_was_stable() -> None:
    assert scar_change(VEGETATED, STRIPPED, VEGETATED, VEGETATED).all()


def test_missing_data_is_not_a_scar() -> None:
    pre = {k: v.copy() for k, v in VEGETATED.items()}
    pre["blue"][0] = np.nan
    assert not scar_change(pre, STRIPPED)[0]
