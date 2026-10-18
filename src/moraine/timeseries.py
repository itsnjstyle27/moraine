"""Statistics on one lake's yearly area series: trend, change point, drainage events.

All functions are pure (arrays in, numbers out) so they are easy to test.

* **Trend:** Theil-Sen slope (median of pairwise slopes, robust to the odd bad year) with its
  95% confidence interval, and the Mann-Kendall test (Kendall's tau of area against year) for
  significance. Standard for short, noisy environmental series.
* **Change point:** the best single break in a continuous piecewise-linear fit, kept only if it
  improves the BIC by more than ``MIN_BIC_GAIN`` over a straight line.
* **Drainage:** a drop of at least ``DRAINAGE_FRACTION`` (and ``DRAINAGE_MIN_KM2``) between
  consecutive good years that does not recover in the next ``DRAINAGE_CONFIRM`` observations.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

MIN_POINTS_TREND = 6
MIN_POINTS_SEGMENT = 5
MIN_BIC_GAIN = 6.0
ALPHA = 0.05
DRAINAGE_FRACTION = 0.30
DRAINAGE_MIN_KM2 = 0.05
DRAINAGE_CONFIRM = 2


@dataclass(frozen=True)
class TrendResult:
    slope: float  # km2 per year
    slope_low: float
    slope_high: float
    intercept: float
    p_value: float
    significant: bool


@dataclass(frozen=True)
class ChangePoint:
    year: int
    rate_before: float
    rate_after: float
    bic_gain: float


def theil_sen_trend(years: np.ndarray, area: np.ndarray) -> TrendResult | None:
    if len(years) < MIN_POINTS_TREND or np.ptp(years) == 0:
        return None
    slope, intercept, low, high = stats.theilslopes(area, years, alpha=1 - 0.95)
    if np.allclose(area, area[0]):
        p = 1.0
    else:
        p = float(stats.kendalltau(years, area).pvalue)
    significant = p < ALPHA and (low > 0 or high < 0)
    return TrendResult(float(slope), float(low), float(high), float(intercept), p, significant)


def _bic(rss: float, n: int, k: int) -> float:
    rss = max(rss, 1e-12)
    return n * np.log(rss / n) + k * np.log(n)


def _hinge_fit(years: np.ndarray, area: np.ndarray, brk: float) -> tuple[float, float, float]:
    """Continuous piecewise-linear least squares with one hinge; returns (rss, rate_before, rate_after)."""
    X = np.column_stack([np.ones_like(years), years - brk, np.maximum(0.0, years - brk)])
    coef, *_ = np.linalg.lstsq(X, area, rcond=None)
    rss = float(np.sum((X @ coef - area) ** 2))
    return rss, float(coef[1]), float(coef[1] + coef[2])


def change_point(years: np.ndarray, area: np.ndarray) -> ChangePoint | None:
    n = len(years)
    if n < 2 * MIN_POINTS_SEGMENT:
        return None
    X = np.column_stack([np.ones_like(years), years])
    coef, *_ = np.linalg.lstsq(X, area, rcond=None)
    bic_line = _bic(float(np.sum((X @ coef - area) ** 2)), n, 2)
    best: ChangePoint | None = None
    for i in range(MIN_POINTS_SEGMENT - 1, n - MIN_POINTS_SEGMENT):
        brk = float(years[i])
        rss, before, after = _hinge_fit(years, area, brk)
        gain = bic_line - _bic(rss, n, 4)  # 3 coefficients + the break position
        if gain > MIN_BIC_GAIN and (best is None or gain > best.bic_gain):
            best = ChangePoint(int(brk), before, after, float(gain))
    return best


def drainage_years(years: np.ndarray, area: np.ndarray) -> list[int]:
    events = []
    for i in range(1, len(years)):
        prev, cur = area[i - 1], area[i]
        drop = prev - cur
        if prev <= 0 or drop < DRAINAGE_MIN_KM2 or drop / prev < DRAINAGE_FRACTION:
            continue
        # Must not bounce back in the next two observations (a single bad year, or a small lake
        # flickering between years, is not a drainage event); a drop in the final year cannot
        # be confirmed yet and is not reported.
        following = area[i + 1 : i + 1 + DRAINAGE_CONFIRM]
        if following.size == 0 or np.any(following > prev * (1 - DRAINAGE_FRACTION / 2)):
            continue
        events.append(int(years[i]))
    return events


def area_uncertainty_km2(perimeter_m: float, pixel_m: float) -> float:
    """Half a pixel along the whole shoreline (Hanshaw and Bookhagen 2014)."""
    return perimeter_m * pixel_m / 2.0 / 1e6
