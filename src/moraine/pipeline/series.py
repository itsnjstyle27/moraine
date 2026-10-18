"""Stage: per-lake area series with uncertainty and quality, plus trend statistics.

Quality of a lake-year:

* ``good``: at least ``GOOD_SHARE`` of the lake's maximum footprint was observed clearly
* ``partial``: at least ``PARTIAL_SHARE`` observed; the area is a lower bound
* ``missing``: less than that; no area is reported

Trends, change points and drainage events use good years only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import ndimage

from moraine.config import RegionConfig
from moraine.log import get_logger
from moraine.pipeline import lakes as lakes_stage
from moraine.pipeline.scenes import load_selection, sensors_for_year
from moraine.pipeline.water import RESOLUTION, mapping_terrain
from moraine.timeseries import area_uncertainty_km2, change_point, drainage_years, theil_sen_trend

log = get_logger(__name__)

GOOD_SHARE = 0.85
PARTIAL_SHARE = 0.5


def quality(observed_share: float) -> str:
    if observed_share >= GOOD_SHARE:
        return "good"
    if observed_share >= PARTIAL_SHARE:
        return "partial"
    return "missing"


def run(
    region: RegionConfig, *, method: str = "rules", tag: str = "", max_year: int | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    out_dir = region.paths.series / (method + (f"@{tag}" if tag else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    obs = lakes_stage.load_observations(region, method, tag)
    outlines = lakes_stage.load_outlines(region, method, tag)
    if max_year is not None:
        obs = obs[obs.year <= max_year]
        outlines = outlines[outlines.year <= max_year]

    perimeter = outlines.set_index(["lake_id", "year"]).perimeter_m
    sensors_by_year = {
        year: [s for s in sensors_for_year(year) if load_selection(region, s, year)]
        for year in sorted(obs.year.unique())
    }

    obs = obs.copy()
    obs["quality"] = obs.observed_share.map(quality)
    obs["area_km2"] = np.where(obs.quality == "missing", np.nan, obs.area_m2 / 1e6)
    per = perimeter.reindex(pd.MultiIndex.from_frame(obs[["lake_id", "year"]])).to_numpy()
    obs["area_err_km2"] = [
        area_uncertainty_km2(p, RESOLUTION) if np.isfinite(p) and q != "missing" else np.nan
        for p, q in zip(per, obs.quality, strict=True)
    ]
    obs["sensors"] = obs.year.map(lambda y: ",".join(sensors_by_year.get(y, [])))
    obs = obs.sort_values(["lake_id", "year"]).reset_index(drop=True)
    obs.to_parquet(out_dir / "series.parquet", index=False)

    # Static attributes from the footprint: elevation and maximum extent.
    footprints, grid = lakes_stage.footprints(region, method, tag)
    fp_table = pd.read_csv(region.paths.lakes / (method + (f"@{tag}" if tag else "")) / "footprints.csv")
    terrain = mapping_terrain(region, grid)
    index = fp_table.footprint.to_numpy()
    elevation = ndimage.median(np.nan_to_num(terrain.dem), footprints, index)
    extent = (
        ndimage.sum_labels(np.ones(footprints.shape, dtype=np.uint8), footprints, index)
        * grid.pixel_area_m2
        / 1e6
    )
    statics = fp_table.assign(elevation_m=elevation, max_extent_km2=extent).set_index("lake_id")

    rows = []
    for lake_id, group in obs.groupby("lake_id", sort=False):
        good = group[(group.quality == "good") & group.area_km2.notna()]
        years = good.year.to_numpy(dtype=float)
        area = good.area_km2.to_numpy(dtype=float)
        trend = theil_sen_trend(years, area)
        cp = change_point(years, area) if trend else None
        present = good[good.area_km2 > 0]
        row = {
            "lake_id": lake_id,
            "good_years": len(good),
            "first_year": int(present.year.iloc[0]) if len(present) else None,
            "first_area_km2": float(present.area_km2.iloc[0]) if len(present) else None,
            "last_year": int(good.year.iloc[-1]) if len(good) else None,
            "last_area_km2": float(good.area_km2.iloc[-1]) if len(good) else None,
            "slope_km2_yr": trend.slope if trend else None,
            "slope_low": trend.slope_low if trend else None,
            "slope_high": trend.slope_high if trend else None,
            "p_value": trend.p_value if trend else None,
            "significant": bool(trend.significant) if trend else False,
            "change_point_year": cp.year if cp else None,
            "rate_before": cp.rate_before if cp else None,
            "rate_after": cp.rate_after if cp else None,
            "drainage_years": ",".join(str(y) for y in drainage_years(years, area)),
        }
        rows.append(row)
    trends = (
        pd.DataFrame(rows).set_index("lake_id").join(statics[["lon", "lat", "elevation_m", "max_extent_km2"]])
    )
    trends.to_parquet(out_dir / "trends.parquet")
    log.info(
        "Series: %d lakes, %d with a trend, %d significantly growing, %d shrinking, %d with a change point",
        len(trends),
        int(trends.slope_km2_yr.notna().sum()),
        int(((trends.slope_km2_yr > 0) & trends.significant).sum()),
        int(((trends.slope_km2_yr < 0) & trends.significant).sum()),
        int(trends.change_point_year.notna().sum()),
    )
    return obs, trends


def load(region: RegionConfig, method: str = "rules", tag: str = "") -> tuple[pd.DataFrame, pd.DataFrame]:
    d = region.paths.series / (method + (f"@{tag}" if tag else ""))
    return pd.read_parquet(d / "series.parquet"), pd.read_parquet(d / "trends.parquet")
