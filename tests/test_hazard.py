import numpy as np
import pytest

from moraine.hazard import LakeFactors, factor_scores, hazard_score, terrain_factors, volume_mcm


def factors(**overrides: object) -> LakeFactors:
    base = {
        "volume_mcm": 10.0,
        "growth_pct_decade": 25.0,
        "growth_significant": True,
        "distance_to_ice_m": 0.0,
        "trigger_share": 0.2,
        "outlet_gradient_m_km": 110.0,
        "upstream_volume_mcm": 0.0,
    }
    base.update(overrides)
    return LakeFactors(**base)  # type: ignore[arg-type]


def test_scores_are_bounded_and_monotone() -> None:
    small = factor_scores(factors(volume_mcm=0.05))
    big = factor_scores(factors(volume_mcm=500.0))
    assert small["volume"] == 0.0
    assert big["volume"] == 1.0
    assert factor_scores(factors(volume_mcm=10.0))["volume"] == pytest.approx(2 / 3)
    for s in factor_scores(factors()).values():
        assert 0.0 <= s <= 1.0


def test_insignificant_growth_counts_half() -> None:
    sig = factor_scores(factors(growth_significant=True))["growth"]
    insig = factor_scores(factors(growth_significant=False))["growth"]
    assert insig == pytest.approx(sig / 2)


def test_glacier_contact_decays_with_distance() -> None:
    assert factor_scores(factors(distance_to_ice_m=30))["glacier_contact"] == 1.0
    assert 0 < factor_scores(factors(distance_to_ice_m=300))["glacier_contact"] < 1
    assert factor_scores(factors(distance_to_ice_m=700))["glacier_contact"] == 0.0
    assert factor_scores(factors(distance_to_ice_m=float("inf")))["glacier_contact"] == 0.0


def test_hazard_is_weighted_mean() -> None:
    all_max = dict.fromkeys(factor_scores(factors()), 1.0)
    assert hazard_score(all_max) == pytest.approx(1.0)


def test_terrain_factors_on_synthetic_cirque() -> None:
    res = 30.0
    n = 120
    yy, xx = np.mgrid[0:n, 0:n]
    dem = np.full((n, n), 5000.0)
    dem[:40, :] = 5000 + (40 - yy[:40, :]) * res * np.tan(np.radians(40))  # steep headwall to the north
    slope = np.zeros((n, n))
    slope[:40, :] = 40.0
    lake = (yy - 60) ** 2 + (xx - 60) ** 2 <= 10**2
    ice = np.zeros((n, n), bool)
    ice[:30, :] = True
    elev, d_ice, share = terrain_factors(lake, dem, slope, ice, res)
    assert elev == pytest.approx(5000.0)
    assert d_ice == pytest.approx((50 - 30) * res, abs=2 * res)
    assert 0.05 < share < 0.6


def test_volume_matches_huggel() -> None:
    # 1 km2 lake: 0.104 * 1e6**1.42 m3 = 36.0 million m3
    assert volume_mcm(1.0) == pytest.approx(0.104 * 1e6**1.42 / 1e6)
