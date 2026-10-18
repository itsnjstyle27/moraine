"""Stage: hazard factors, flood scenarios, exposure, risk tiers and ranking for every lake.

Risk combines how likely and how large an outburst could be (hazard) with what lies in its path
(exposure). Ranking uses the geometric mean of the two scores; tiers use a risk matrix so that a
lake needs both elevated hazard and exposed assets to reach the top tier:

==========  =========  ===========  =========
Hazard      Exposure   high         medium     low
==========  =========  ===========  =========
high                   very high    high       moderate
medium                 high         moderate   low
low                    moderate     low        low
==========  =========  ===========  =========
"""

from __future__ import annotations

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point

from moraine import exposure, hazard
from moraine.config import RegionConfig
from moraine.flood.scenario import FloodScenario, assess_exposure, simulate
from moraine.log import get_logger
from moraine.pipeline import lakes as lakes_stage
from moraine.pipeline import series as series_stage
from moraine.pipeline.water import RESOLUTION, mapping_terrain
from moraine.terrain import cached_dem, cached_ice

log = get_logger(__name__)

MIN_FLOOD_AREA_KM2 = 0.02
MIN_GOOD_YEARS = 4
CASCADE_SEARCH_M = 30_000.0
HAZARD_CLASS = (0.30, 0.50)  # medium, high
EXPOSURE_CLASS = (0.20, 0.50)
TIER_ORDER = {"very_high": 0, "high": 1, "moderate": 2, "low": 3, "insufficient_data": 4}
TIER_MATRIX = {
    ("high", "high"): "very_high",
    ("high", "medium"): "high",
    ("medium", "high"): "high",
    ("high", "low"): "moderate",
    ("medium", "medium"): "moderate",
    ("low", "high"): "moderate",
}


def _class(value: float, cuts: tuple[float, float]) -> str:
    return "high" if value >= cuts[1] else "medium" if value >= cuts[0] else "low"


def exposure_index(buildings: int, hydropower: int, bridges: int, roads_km: float) -> float:
    """0-1 index of what an outburst would reach: buildings dominate, then critical assets."""
    b = math.log10(1 + buildings) / math.log10(1 + 2000)
    value = (
        0.5 * min(b, 1.0)
        + 0.25 * min(hydropower, 3) / 3
        + 0.15 * min(bridges, 10) / 10
        + 0.10 * min(roads_km, 20) / 20
    )
    return float(min(1.0, value))


def tier(hazard_score: float, exposure_score: float, good_years: int) -> str:
    if good_years < MIN_GOOD_YEARS:
        return "insufficient_data"
    return TIER_MATRIX.get(
        (_class(hazard_score, HAZARD_CLASS), _class(exposure_score, EXPOSURE_CLASS)), "low"
    )


def latest_outlines(outlines: gpd.GeoDataFrame, series: pd.DataFrame) -> gpd.GeoDataFrame:
    """Each lake's outline in its latest good year (or latest year with an outline)."""
    good = series[(series.quality == "good") & (series.area_km2 > 0)][["lake_id", "year"]]
    merged = outlines.merge(good, on=["lake_id", "year"], how="inner")
    latest_good = merged.sort_values("year").groupby("lake_id").tail(1)
    fallback = (
        outlines[~outlines.lake_id.isin(latest_good.lake_id)].sort_values("year").groupby("lake_id").tail(1)
    )
    return gpd.GeoDataFrame(pd.concat([latest_good, fallback], ignore_index=True), crs=outlines.crs)


def _scenario_record(lake_id: str, sc: FloodScenario, to_ll: Transformer) -> dict[str, object]:
    def ll(x: float, y: float) -> tuple[float, float]:
        lon, lat = to_ll.transform(x, y)
        return round(lon, 5), round(lat, 5)

    return {
        "lake_id": lake_id,
        "volume_m3": list(sc.volume_m3),
        "released_m3": sc.released_m3,
        "peak": asdict(sc.peak) | {"low": sc.peak.low, "central": sc.peak.central, "high": sc.peak.high},
        "reach_m": sc.reach_m,
        "buildings": sc.buildings,
        "roads_m": sc.roads_m,
        "bridges": sc.bridges,
        "hydropower": sc.hydropower,
        "stations": [
            {
                "chainage_m": round(s.chainage_m, 1),
                "lonlat": ll(s.x, s.y),
                "bed_m": round(s.bed_m, 1),
                "peak_m3s": round(s.peak_m3s, 1),
                "front_s": s.front_s,
                "peak_time_s": s.peak_time_s,
                "depth_m": round(s.depth_m, 2),
                "width_m": round(s.width_m, 1),
            }
            for s in sc.stations
        ],
        "arrivals": [
            {
                "name": a.name,
                "kind": a.kind,
                "chainage_m": a.chainage_m,
                "arrival_s": a.arrival_s,
                "peak_m3s": a.peak_m3s,
                "depth_m": a.depth_m,
                "lonlat": ll(a.x, a.y),
            }
            for a in sc.arrivals
        ],
    }


FLOOD_WORKERS = 4
_WORKER: dict[str, Any] = {}


def _init_worker(region_name: str) -> None:
    """Load what every flood scenario needs once per worker process."""
    from moraine.config import load_region
    from moraine.log import setup_logging

    setup_logging("WARNING")
    region = load_region(region_name)
    grid = region.flood_grid(30.0)
    dem = cached_dem(region.paths, grid, name="dem_flood")
    to_proj = Transformer.from_crs("EPSG:4326", region.crs, always_xy=True)
    _WORKER.update(
        grid=grid,
        dem=np.nan_to_num(dem, nan=float(np.nanmax(dem))),
        buildings=exposure.buildings(region),
        osm=exposure.osm_features(region),
        pois=[(p.name, p.kind, *to_proj.transform(p.lon, p.lat)) for p in region.points],
    )


def _simulate_worker(job: tuple[str, bytes]) -> tuple[str, FloodScenario | None, str | None]:
    lake_id, wkb = job
    geom = shapely.from_wkb(wkb)
    try:
        sc = simulate(geom, geom.area, _WORKER["dem"], _WORKER["grid"])
        return lake_id, assess_exposure(sc, _WORKER["buildings"], _WORKER["osm"], _WORKER["pois"]), None
    except (ValueError, RuntimeError) as exc:
        return lake_id, None, str(exc)


def run(region: RegionConfig, *, method: str = "rules", tag: str = "") -> pd.DataFrame:
    suffix = method + (f"@{tag}" if tag else "")
    out_dir = region.paths.hazard / suffix
    flood_dir = region.paths.flood / suffix
    flood_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    series, trends = series_stage.load(region, method, tag)
    outlines = lakes_stage.load_outlines(region, method, tag)
    latest = latest_outlines(outlines, series).set_index("lake_id")
    trends = trends[trends.index.isin(latest.index)]

    grid = region.mapping_grid(RESOLUTION)
    terrain = mapping_terrain(region, grid)
    ice = cached_ice(region.paths, grid)
    # Make sure the shared inputs exist before the flood workers start reading them.
    cached_dem(region.paths, region.flood_grid(30.0), name="dem_flood")
    exposure.buildings(region)
    exposure.osm_features(region)
    names = exposure.lake_names(region)
    to_ll = Transformer.from_crs(region.crs, "EPSG:4326", always_xy=True)

    pad = int(hazard.TRIGGER_RADIUS_M / RESOLUTION) + 3
    rows = []
    scenarios: dict[str, FloodScenario] = {}
    flood_jobs: list[tuple[str, bytes]] = []
    for n, (lake_id, t) in enumerate(trends.iterrows(), start=1):
        geom = latest.loc[lake_id, "geometry"]
        area_km2 = float(geom.area / 1e6)
        # Terrain factors in a window around the lake.
        win = grid.window_for_bounds(geom.bounds, pad=pad)
        sub = grid.window_grid(win)
        sl = (
            slice(int(win.row_off), int(win.row_off + win.height)),
            slice(int(win.col_off), int(win.col_off + win.width)),
        )
        mask = rasterio.features.rasterize(
            [(geom, 1)], out_shape=sub.shape, transform=sub.transform, fill=0, dtype="uint8"
        ).astype(bool)
        if not mask.any():
            continue
        elevation, d_ice, trigger_share = hazard.terrain_factors(
            mask, terrain.dem[sl], terrain.slope[sl], ice[sl], RESOLUTION
        )

        mean_area = float(
            series[(series.lake_id == lake_id) & (series.quality == "good")].area_km2.mean() or area_km2
        )
        growth = None
        if pd.notna(t.slope_km2_yr) and mean_area > 0:
            growth = 100.0 * float(t.slope_km2_yr) * 10 / max(mean_area, 0.01)

        if area_km2 >= MIN_FLOOD_AREA_KM2:
            flood_jobs.append((str(lake_id), geom.wkb))
        rows.append(
            {
                "lake_id": lake_id,
                "area_km2": area_km2,
                "area_year": int(latest.loc[lake_id, "year"]),
                "elevation_m": elevation,
                "distance_to_ice_m": d_ice,
                "trigger_share": trigger_share,
                "growth_pct_decade": growth,
                "growth_significant": bool(t.significant),
                "outlet_gradient_m_km": None,
                "good_years": int(t.good_years),
            }
        )
        if n % 100 == 0:
            log.info("Terrain factors for %d of %d lakes", n, len(trends))

    table = pd.DataFrame(rows).set_index("lake_id")

    # Flood scenarios in parallel: each worker loads the DEM and exposure data once.
    workers = max(1, min(FLOOD_WORKERS, (os.cpu_count() or 2) - 2))
    log.info("Simulating %d flood scenarios on %d workers", len(flood_jobs), workers)
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(region.name,)) as pool:
        for n, (lake_id, sc, error) in enumerate(
            pool.map(_simulate_worker, flood_jobs, chunksize=4), start=1
        ):
            if sc is None:
                log.warning("%s: flood scenario failed (%s)", lake_id, error)
                continue
            scenarios[lake_id] = sc
            k = min(2, len(sc.stations) - 1)
            drop = sc.stations[0].bed_m - sc.stations[k].bed_m
            table.loc[lake_id, "outlet_gradient_m_km"] = 1000.0 * drop / max(sc.stations[k].chainage_m, 1.0)
            if n % 25 == 0:
                log.info("Flood scenarios: %d of %d", n, len(flood_jobs))

    # Cascades: a lake inherits the volume of lakes whose flood path runs into it.
    upstream = dict.fromkeys(table.index, 0.0)
    lake_geoms = latest.loc[table.index, "geometry"]
    lake_index = gpd.GeoDataFrame(geometry=lake_geoms.values, index=lake_geoms.index, crs=region.crs)
    for lake_id, sc in scenarios.items():
        head = [(s.x, s.y) for s in sc.stations if s.chainage_m <= CASCADE_SEARCH_M]
        if len(head) < 2:
            continue
        hits = lake_index[lake_index.intersects(LineString(head).buffer(60))].index
        for other in hits:
            if other != lake_id:
                upstream[other] += hazard.volume_mcm(table.loc[lake_id, "area_km2"])

    records = []
    for lake_id, r in table.iterrows():
        factors = hazard.LakeFactors(
            volume_mcm=hazard.volume_mcm(r.area_km2),
            growth_pct_decade=None if pd.isna(r.growth_pct_decade) else float(r.growth_pct_decade),
            growth_significant=bool(r.growth_significant),
            distance_to_ice_m=float(r.distance_to_ice_m),
            trigger_share=float(r.trigger_share),
            outlet_gradient_m_km=None if pd.isna(r.outlet_gradient_m_km) else float(r.outlet_gradient_m_km),
            upstream_volume_mcm=upstream[lake_id],
        )
        scores = hazard.factor_scores(factors)
        h = hazard.hazard_score(scores)
        sc = scenarios.get(lake_id)
        e = exposure_index(sc.buildings, sc.hydropower, sc.bridges, sc.roads_m / 1000) if sc else 0.0
        settlement = next((a for a in sc.arrivals if a.kind in ("town", "village")), None) if sc else None
        records.append(
            {
                "lake_id": lake_id,
                **{f"factor_{k}": v for k, v in hazard.factor_values(factors).items()},
                **{f"score_{k}": v for k, v in scores.items()},
                "hazard": h,
                "exposure": e,
                "risk": math.sqrt(h * e),
                "tier": tier(h, e, int(r.good_years)),
                "volume_mcm": factors.volume_mcm,
                "glacier_contact": factors.distance_to_ice_m <= hazard.CONTACT_M,
                "buildings": sc.buildings if sc else None,
                "bridges": sc.bridges if sc else None,
                "hydropower": sc.hydropower if sc else None,
                "roads_km": sc.roads_m / 1000 if sc else None,
                "nearest_settlement": settlement.name if settlement else None,
                "first_arrival_min": settlement.arrival_s / 60 if settlement else None,
                "has_flood": sc is not None,
            }
        )
    risk = pd.DataFrame(records).set_index("lake_id").join(table)
    # Rank: risk first, hazard breaks ties (lakes with no exposure still ranked by hazard).
    # Rank by tier first, then by risk score within the tier, so the list never shows a lower
    # tier above a higher one. Lakes with too few good years come last: they are unjudged.
    risk["tier_order"] = risk.tier.map(TIER_ORDER)
    risk = risk.sort_values(["tier_order", "risk", "hazard"], ascending=[True, False, False]).drop(
        columns="tier_order"
    )
    risk["rank"] = np.arange(1, len(risk) + 1)
    risk["name"] = _match_names(latest.loc[risk.index], names, region)
    risk.to_parquet(out_dir / "risk.parquet")

    for lake_id, sc in scenarios.items():
        record = _scenario_record(lake_id, sc, to_ll)
        (flood_dir / f"{lake_id}.json").write_text(json.dumps(record), encoding="utf-8")
        geoms = gpd.GeoDataFrame(
            {"kind": ["path", "inundation"]}, geometry=[sc.path_line, sc.inundation], crs=region.crs
        ).to_crs("EPSG:4326")
        (flood_dir / f"{lake_id}.geojson").write_text(geoms.to_json(drop_id=True), encoding="utf-8")

    log.info("Risk tiers: %s", risk.tier.value_counts().to_dict())
    return risk


def _match_names(lakes: gpd.GeoDataFrame, names: gpd.GeoDataFrame, region: RegionConfig) -> list[str | None]:
    """Name each lake from OSM water-body labels inside or near it (Latin names only), plus the
    replay lake from the region config."""
    out: list[str | None] = []
    replay_pt = None
    if region.replay:
        x, y = Transformer.from_crs("EPSG:4326", region.crs, always_xy=True).transform(
            region.replay.lake_lon, region.replay.lake_lat
        )
        replay_pt = Point(x, y)
    for geom in lakes.geometry:
        name = None
        if replay_pt is not None and geom.buffer(150).contains(replay_pt):
            name = region.replay.lake_name if region.replay else None
        else:
            near = names[names.geometry.within(geom.buffer(200))]
            for candidate in near.name:
                if isinstance(candidate, str) and candidate.isascii():
                    name = candidate
                    break
        out.append(name)
    return out


def load(region: RegionConfig, method: str = "rules", tag: str = "") -> pd.DataFrame:
    return pd.read_parquet(region.paths.hazard / (method + (f"@{tag}" if tag else "")) / "risk.parquet")


def flood_record(
    region: RegionConfig, lake_id: str, method: str = "rules", tag: str = ""
) -> dict[str, object] | None:
    path = region.paths.flood / (method + (f"@{tag}" if tag else "")) / f"{lake_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def flood_geojson_path(region: RegionConfig, lake_id: str, method: str = "rules", tag: str = "") -> Path:
    return region.paths.flood / (method + (f"@{tag}" if tag else "")) / f"{lake_id}.geojson"
