import numpy as np
import pytest

from moraine.timeseries import area_uncertainty_km2, change_point, drainage_years, theil_sen_trend

YEARS = np.arange(1990, 2024, dtype=float)


def test_trend_recovers_slope_and_is_significant() -> None:
    rng = np.random.default_rng(1)
    area = 0.5 + 0.02 * (YEARS - 1990) + rng.normal(0, 0.01, len(YEARS))
    result = theil_sen_trend(YEARS, area)
    assert result is not None
    assert result.slope == pytest.approx(0.02, abs=0.002)
    assert result.significant
    assert result.slope_low < 0.02 < result.slope_high


def test_trend_on_noise_is_not_significant() -> None:
    rng = np.random.default_rng(2)
    area = 0.5 + rng.normal(0, 0.02, len(YEARS))
    result = theil_sen_trend(YEARS, area)
    assert result is not None and not result.significant


def test_trend_robust_to_one_outlier() -> None:
    area = 0.3 + 0.01 * (YEARS - 1990)
    area[10] = 5.0
    result = theil_sen_trend(YEARS, area)
    assert result is not None and result.slope == pytest.approx(0.01, abs=1e-3)


def test_too_few_points_gives_no_trend() -> None:
    assert theil_sen_trend(YEARS[:4], np.ones(4)) is None


def test_change_point_found_at_acceleration() -> None:
    area = np.where(YEARS < 2005, 0.5, 0.5 + 0.05 * (YEARS - 2005))
    cp = change_point(YEARS, area)
    assert cp is not None
    assert abs(cp.year - 2005) <= 1
    assert cp.rate_before == pytest.approx(0.0, abs=0.005)
    assert cp.rate_after == pytest.approx(0.05, abs=0.005)


def test_no_change_point_on_straight_line() -> None:
    rng = np.random.default_rng(3)
    area = 0.5 + 0.01 * (YEARS - 1990) + rng.normal(0, 0.005, len(YEARS))
    assert change_point(YEARS, area) is None


def test_drainage_detected_but_not_single_bad_year() -> None:
    years = np.arange(2015, 2026, dtype=float)
    drained = np.array([1.6, 1.62, 1.65, 1.66, 1.67, 1.68, 1.67, 1.67, 0.6, 0.62, 0.61])
    assert drainage_years(years, drained) == [2023]
    blip = np.array([1.0, 1.0, 1.0, 0.4, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0])
    assert drainage_years(years, blip) == []
    late_blip = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.4, 0.4, 1.0])
    assert drainage_years(years, late_blip) == []


def test_drainage_ignores_small_lakes_and_unconfirmed_final_year() -> None:
    years = np.arange(2015, 2021, dtype=float)
    small = np.array([0.07, 0.07, 0.07, 0.03, 0.03, 0.03])  # 0.04 km2 lost is below the floor
    assert drainage_years(years, small) == []
    final = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 0.3])
    assert drainage_years(years, final) == []


def test_area_uncertainty() -> None:
    # 4 km shoreline at 30 m pixels: 4000 * 15 m2 = 0.06 km2
    assert area_uncertainty_km2(4000, 30) == pytest.approx(0.06)
