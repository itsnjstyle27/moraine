"""Stage: the South Lhonak replay, an honest test on a real disaster.

1. **Blind ranking.** Re-run water mapping for the event year using only acquisitions up to the
   cutoff (30 Sep 2023), then lakes, series and risk. Where does the lake that burst rank?
2. **What happened to the lake.** Lake area from acquisitions before the cutoff and after the
   event (4 Oct 2023), compared with independent measurements (Planet imagery).
3. **Observed flood scar.** Sentinel-2 composites before and after the event, compared along
   the valley floor: vegetation stripped, fresh sediment, new water, beyond the change seen over
   the same weeks of the previous year (seasonal change).
4. **Simulated vs observed.** The blind flood scenario (the model's default release) against the
   scar, and the wave travel time to Chungthang against what was reported after the event.
   Independent reference values live in the region config, not in code.
"""

from __future__ import annotations

import json
import warnings
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal, cast

import geopandas as gpd
import numpy as np
import pandas as pd
import pystac_client
import rasterio.features
from pyproj import Transformer
from rasterio.errors import RasterioIOError
from rasterio.windows import Window
from scipy import ndimage
from scipy.spatial import cKDTree
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from moraine import exposure
from moraine.config import RegionConfig, ReplayReference
from moraine.export import frames as frame_lib
from moraine.export import schema as S
from moraine.flood.scenario import FloodScenario, assess_exposure, simulate
from moraine.grid import Grid
from moraine.imagery.acquire import read_observation
from moraine.imagery.sensors import SENTINEL2
from moraine.imagery.stac import STAC_URL, search_acquisitions
from moraine.log import get_logger
from moraine.paths import WEB_DATA_DIR
from moraine.pipeline import assess as assess_stage
from moraine.pipeline import lakes as lakes_stage
from moraine.pipeline import series as series_stage
from moraine.pipeline import water as water_stage
from moraine.pipeline.lakes import polygons
from moraine.terrain import cached_dem

log = get_logger(__name__)

TAG = "replay"
POST_TAG = "post"
SCAR_BUFFER_M = 2000.0
SCAR_MAX_HEIGHT_M = 60.0
SCAR_STATION_RADIUS_M = 300.0
SCAR_MAX_SCENE_CLOUD = 40.0
SCAR_NDVI_DROP = 0.15
SCAR_BRIGHTENING = 0.05
Quality = Literal["good", "partial", "missing"]


@dataclass
class Scar:
    mask: np.ndarray
    grid: Grid
    geometry: BaseGeometry | None


def _lake_at(outlines: gpd.GeoDataFrame, point: Point) -> str | None:
    hits = outlines[outlines.geometry.buffer(150).contains(point)]
    return None if hits.empty else str(hits.lake_id.mode().iloc[0])


def _composite(
    region: RegionConfig, grid: Grid, windows: list[Window], interval: str
) -> dict[str, np.ndarray]:
    """Per-pixel median of clear Sentinel-2 looks over the flood corridor."""
    client = pystac_client.Client.open(STAC_URL)
    acqs = search_acquisitions(SENTINEL2, grid.lonlat_bounds(), interval, SCAR_MAX_SCENE_CLOUD, client)
    log.info("Scar composite %s: %d acquisitions", interval, len(acqs))
    if not acqs:
        raise RuntimeError(f"no Sentinel-2 acquisitions for {interval}")
    bands = ("blue", "green", "red", "nir", "swir1")
    # Keep only the corridor windows of each look (a fraction of the grid) to bound memory.
    slices = [
        (slice(int(w.row_off), int(w.row_off + w.height)), slice(int(w.col_off), int(w.col_off + w.width)))
        for w in windows
    ]
    stacks: dict[tuple[int, str], list[np.ndarray]] = {(i, b): [] for i in range(len(slices)) for b in bands}
    for acq in acqs:
        try:
            obs = read_observation(acq, grid, windows)
        except RasterioIOError as exc:
            log.warning("Skipping %s: unreadable (%s)", acq.id, str(exc)[:100])
            continue
        for i, sl in enumerate(slices):
            bad = obs.unusable[sl]
            for band in bands:
                arr = obs.bands[band][sl].astype(np.float32)
                arr[bad] = np.nan
                stacks[(i, band)].append(arr)
        del obs
    out = {b: np.full(grid.shape, np.nan, dtype=np.float32) for b in bands}
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns are expected (clouds)
        for i, sl in enumerate(slices):
            for band in bands:
                if stacks[(i, band)]:
                    out[band][sl] = np.nanmedian(np.stack(stacks[(i, band)]), axis=0)
    return out


def corridor_windows(
    grid: Grid, scenario: FloodScenario, buffer_m: float, segment_km: float = 15.0
) -> list[Window]:
    """Pixel windows covering the flow path in segments (keeps reads to the valley)."""
    windows = []
    stations = scenario.stations
    step = max(1, int(segment_km * 1000 / (stations[1].chainage_m - stations[0].chainage_m)))
    for i in range(0, len(stations), step):
        seg = stations[i : i + step + 1]
        xs, ys = [s.x for s in seg], [s.y for s in seg]
        win = grid.window_for_bounds(
            (min(xs) - buffer_m, min(ys) - buffer_m, max(xs) + buffer_m, max(ys) + buffer_m)
        )
        if win.width > 0 and win.height > 0:
            windows.append(win)
    return windows


def _ndvi(c: dict[str, np.ndarray]) -> np.ndarray:
    return (c["nir"] - c["red"]) / (c["nir"] + c["red"] + 1e-6)


def _mndwi(c: dict[str, np.ndarray]) -> np.ndarray:
    return (c["green"] - c["swir1"]) / (c["green"] + c["swir1"] + 1e-6)


def _brightness(c: dict[str, np.ndarray]) -> np.ndarray:
    return (c["blue"] + c["green"] + c["red"]) / 3


def scar_change(
    pre: dict[str, np.ndarray],
    post: dict[str, np.ndarray],
    control_pre: dict[str, np.ndarray] | None = None,
    control_post: dict[str, np.ndarray] | None = None,
) -> np.ndarray:
    """Flood-scar candidates: vegetation stripped, fresh sediment or new water between the pre-
    and post-event composites, beyond the change seen over the same weeks of a control year.

    The control removes seasonal change (autumn drying, falling rivers): a difference in
    differences. Where the control is missing, no correction is applied.
    """
    d_ndvi = _ndvi(pre) - _ndvi(post)
    d_bright = _brightness(post) - _brightness(pre)
    new_water = (_mndwi(post) > 0.0) & (_mndwi(pre) < 0.0)
    if control_pre is not None and control_post is not None:
        d_ndvi = d_ndvi - np.nan_to_num(_ndvi(control_pre) - _ndvi(control_post), nan=0.0)
        d_bright = d_bright - np.nan_to_num(_brightness(control_post) - _brightness(control_pre), nan=0.0)
        new_water &= ~((_mndwi(control_post) > 0.0) & (_mndwi(control_pre) < 0.0))
    stripped = (d_ndvi > SCAR_NDVI_DROP) & (_ndvi(post) < 0.4)
    sediment = (d_bright > SCAR_BRIGHTENING) & (_ndvi(post) < 0.35)
    valid = ~np.isnan(_brightness(pre)) & ~np.isnan(_brightness(post))
    return (stripped | sediment | new_water) & valid


def map_scar(region: RegionConfig, scenario: FloodScenario, event: date) -> Scar:
    grid = region.flood_grid(30.0)
    dem = cached_dem(region.paths, grid, name="dem_flood")
    windows = corridor_windows(grid, scenario, SCAR_BUFFER_M)

    def period(start: date, days: tuple[int, int]) -> str:
        return f"{start + timedelta(days=days[0])}/{start + timedelta(days=days[1])}"

    pre = _composite(region, grid, windows, period(event, (-40, -1)))
    post = _composite(region, grid, windows, period(event, (3, 60)))
    control_event = event.replace(year=event.year - 1)
    control_pre: dict[str, np.ndarray] | None
    control_post: dict[str, np.ndarray] | None
    try:
        control_pre = _composite(region, grid, windows, period(control_event, (-40, -1)))
        control_post = _composite(region, grid, windows, period(control_event, (3, 60)))
    except RuntimeError as exc:
        log.warning("No control-year composites (%s); scar is not corrected for seasonal change", exc)
        control_pre = control_post = None
    change = scar_change(pre, post, control_pre, control_post)

    # Valley floor: within the corridor and at most SCAR_MAX_HEIGHT_M above the nearest point
    # of the flow path (a height-above-channel test).
    st_xy = np.array([(s.x, s.y) for s in scenario.stations])
    st_bed = np.array([s.bed_m for s in scenario.stations])
    tree = cKDTree(st_xy)
    rows, cols = np.nonzero(change)
    xs = grid.transform.c + (cols + 0.5) * grid.resolution
    ys = grid.transform.f - (rows + 0.5) * grid.resolution
    dist, idx = tree.query(np.column_stack([xs, ys]))
    keep = (dist <= SCAR_BUFFER_M) & (dem[rows, cols] - st_bed[idx] <= SCAR_MAX_HEIGHT_M)
    scar = np.zeros(grid.shape, dtype=bool)
    scar[rows[keep], cols[keep]] = True
    scar = ndimage.binary_closing(scar, iterations=1)
    labels, n = ndimage.label(scar)
    sizes = ndimage.sum_labels(scar, labels, np.arange(1, n + 1))
    scar = np.isin(labels, np.flatnonzero(sizes >= 3) + 1)
    geom = unary_union(polygons(scar, grid)) if scar.any() else None
    log.info("Observed scar: %.2f km2", scar.sum() * grid.pixel_area_m2 / 1e6)
    return Scar(mask=scar, grid=grid, geometry=geom)


def compare(
    scenario: FloodScenario, scar: Scar, chungthang_xy: tuple[float, float]
) -> dict[str, float | None]:
    grid = scar.grid
    sim = rasterio.features.rasterize(
        [(scenario.inundation.buffer(60), 1)], out_shape=grid.shape, transform=grid.transform, dtype="uint8"
    ).astype(bool)
    scar_px = scar.mask.sum()
    covered = float((scar.mask & sim).sum() / scar_px) if scar_px else None
    rows, cols = np.nonzero(scar.mask)
    xs = grid.transform.c + (cols + 0.5) * grid.resolution
    ys = grid.transform.f - (rows + 0.5) * grid.resolution
    st_xy = np.array([(s.x, s.y) for s in scenario.stations])
    counts = np.zeros(len(st_xy), dtype=int)
    if len(xs):
        tree = cKDTree(np.column_stack([xs, ys]))
        counts = np.array([len(tree.query_ball_point(p, SCAR_STATION_RADIUS_M)) for p in st_xy])
    with_scar = counts >= 3
    chain = np.array([s.chainage_m for s in scenario.stations]) / 1000
    observed_reach = float(np.max(chain[with_scar])) if with_scar.any() else None
    station_share = float(with_scar[chain <= (observed_reach or 0)].mean()) if observed_reach else None

    d = np.hypot(st_xy[:, 0] - chungthang_xy[0], st_xy[:, 1] - chungthang_xy[1])
    ci = int(np.argmin(d))
    st0, stc = scenario.stations[0], scenario.stations[ci]
    travel = None
    if stc.peak_time_s is not None and st0.peak_time_s is not None:
        travel = (stc.peak_time_s - st0.peak_time_s) / 60
    return {
        "scar_km2": float(scar_px * grid.pixel_area_m2 / 1e6),
        "scar_within_simulated": covered,
        "observed_reach_km": observed_reach,
        "simulated_reach_km": scenario.reach_m / 1000,
        "stations_with_scar": station_share,
        "chungthang_distance_km": float(chain[ci]),
        "chungthang_peak_travel_min": travel,
        "chungthang_peak_m3s": stc.peak_m3s,
    }


def run(region: RegionConfig, *, method: str = "gbm", out_dir: Path = WEB_DATA_DIR) -> S.Replay:
    cfg = region.replay
    if cfg is None:
        raise ValueError(f"region {region.name} has no replay configured")
    year = cfg.cutoff_date.year
    years = list(range(region.first_year, year + 1))

    # 1. Blind ranking with data up to the cutoff.
    water_stage.run(region, [year], method=method, cutoff=cfg.cutoff_date, tag=TAG)
    lakes_stage.run(region, years, method=method, tag=TAG)
    series_stage.run(region, method=method, tag=TAG)
    risk = assess_stage.run(region, method=method, tag=TAG)

    to_proj = Transformer.from_crs("EPSG:4326", region.crs, always_xy=True)
    lake_pt = Point(*to_proj.transform(cfg.lake_lon, cfg.lake_lat))
    outlines = lakes_stage.load_outlines(region, method, TAG)
    lake_id = _lake_at(outlines, lake_pt)
    if lake_id is None or lake_id not in risk.index:
        raise RuntimeError(f"{cfg.lake_name} not found among the mapped lakes")
    r = risk.loc[lake_id]
    rank = int(r["rank"])  # position by risk score among every mapped lake

    # 2. The lake before and after.
    series, _ = series_stage.load(region, method, TAG)
    before = series[(series.lake_id == lake_id) & (series.year == year)].area_km2
    area_before = float(before.iloc[0]) if len(before) and pd.notna(before.iloc[0]) else float(r.area_km2)
    water_stage.run(region, [year], method=method, since=cfg.event_date + timedelta(days=1), tag=POST_TAG)
    post_mask, grid = lakes_stage.year_mask(region, method, year, POST_TAG)
    lake_geom = outlines[(outlines.lake_id == lake_id)].sort_values("year").geometry.iloc[-1]
    near = rasterio.features.rasterize(
        [(lake_geom.buffer(300), 1)], out_shape=grid.shape, transform=grid.transform, dtype="uint8"
    ).astype(bool)
    labels, _ = ndimage.label(post_mask.lake & near)
    area_after = float((labels > 0).sum() * grid.pixel_area_m2 / 1e6) if labels.any() else None

    # 3-4. Simulations and the observed scar.
    flood_grid = region.flood_grid(30.0)
    dem = cached_dem(region.paths, flood_grid, name="dem_flood")
    buildings = exposure.buildings(region)
    osm = exposure.osm_features(region)
    pois = [(p.name, p.kind, *to_proj.transform(p.lon, p.lat)) for p in region.points]
    # Blind scenario only: the model's default release. (Releasing the volume lost between the
    # area before and after would be wrong here: most of the water left by the level dropping,
    # which an area-volume relation cannot see.)
    blind = assess_exposure(simulate(lake_geom, lake_geom.area, dem, flood_grid), buildings, osm, pois)
    scar = map_scar(region, blind, cfg.event_date)
    chungthang = next((p for p in region.points if p.kind == "dam"), region.points[0])
    cxy = to_proj.transform(chungthang.lon, chungthang.lat)
    blind_cmp = compare(blind, scar, cxy)

    # Geometry for the app.
    out_dir.mkdir(parents=True, exist_ok=True)
    replay_dir = out_dir / "replay"
    replay_dir.mkdir(exist_ok=True)
    sim = blind
    gpd.GeoDataFrame(
        {"kind": ["path", "inundation"]}, geometry=[sim.path_line, sim.inundation], crs=region.crs
    ).to_crs("EPSG:4326").to_file(replay_dir / "simulated.geojson", driver="GeoJSON")
    if scar.geometry is not None:
        gpd.GeoDataFrame({"kind": ["scar"]}, geometry=[scar.geometry.simplify(15)], crs=region.crs).to_crs(
            "EPSG:4326"
        ).to_file(replay_dir / "scar.geojson", driver="GeoJSON")

    # Frames: the lake through the years, ending with the first look after the outburst.
    replay_frames, aspect = _frames(
        region,
        lake_id,
        lake_geom,
        series,
        outlines,
        year,
        labels > 0,
        area_after,
        cfg.event_date,
        grid,
        out_dir,
    )

    top = [
        S.ReplayRankEntry(
            lake_id=i,
            name=cast(str | None, _none(t["name"])),
            rank=k + 1,
            risk_score=float(t.risk),
            tier=cast(S.RiskTier, str(t.tier)),
            area_km2=float(t.area_km2),
        )
        for k, (i, t) in enumerate(risk.head(10).iterrows())
    ]
    ref = cfg.reference
    comparisons = _comparisons(blind_cmp, blind, area_before, area_after, ref)
    replay = S.Replay(
        lake_id=lake_id,
        lake_name=cfg.lake_name,
        event_date=cfg.event_date,
        cutoff_date=cfg.cutoff_date,
        pre_event_rank=rank,
        lakes_ranked=len(risk),
        pre_event_tier=cast(S.RiskTier, str(r.tier)),
        top=top,
        area_before_km2=area_before,
        area_after_km2=area_after,
        released_mcm_estimate=blind.released_m3 / 1e6,
        comparisons=comparisons,
        simulated_geometry_url="replay/simulated.geojson",
        observed_scar_url="replay/scar.geojson" if scar.geometry is not None else None,
        frames=replay_frames,
        frame_aspect=aspect,
        findings=_findings(
            cfg.lake_name, rank, len(risk), str(r.tier), area_before, area_after, blind_cmp, blind, ref
        ),
    )
    (out_dir / "replay.json").write_text(
        json.dumps(replay.model_dump(mode="json"), separators=(",", ":")), encoding="utf-8"
    )
    log.info("Replay: %s ranked %d of %d (%s)", cfg.lake_name, rank, len(risk), r.tier)
    return replay


def _none(value: object) -> object:
    return None if value is None or (isinstance(value, float) and np.isnan(value)) else value


def _frames(
    region: RegionConfig,
    lake_id: str,
    lake_geom: object,
    series: pd.DataFrame,
    outlines: gpd.GeoDataFrame,
    year: int,
    post_lake: np.ndarray,
    area_after: float | None,
    event: date,
    grid: Grid,
    out_dir: Path,
) -> tuple[list[S.Frame], float]:
    box = frame_lib.frame_box(lake_geom)
    paths = {
        ("sentinel2" if y >= 2016 else "landsat", y): water_stage.rgb_path(
            region, "sentinel2" if y >= 2016 else "landsat", y, TAG if y == year else ""
        )
        for y in range(region.first_year, year + 1)
    }
    paths[("sentinel2", year + 1)] = water_stage.rgb_path(
        region, "sentinel2", year, POST_TAG
    )  # post-event look
    cache = frame_lib.CompositeCache(paths)
    latest = cache.get("sentinel2", year)
    if latest is None:
        return [], box.aspect
    sub = frame_lib.crop(latest[0], latest[1], box)
    limits = frame_lib.stretch_limits(sub) if sub is not None else (0.0, 0.3)
    geom_by_year = dict(
        zip(
            outlines[outlines.lake_id == lake_id].year.astype(int),
            outlines[outlines.lake_id == lake_id].geometry,
            strict=True,
        )
    )
    group = series[series.lake_id == lake_id].set_index("year")
    frames: list[S.Frame] = []
    for (sensor, y), _ in sorted(paths.items(), key=lambda kv: kv[0][1]):
        if y < 2000 and y % 4:
            continue  # every fourth year before 2000 keeps the strip short
        got = cache.get(sensor, y)
        if got is None:
            continue
        sub = frame_lib.crop(got[0], got[1], box)
        if sub is None:
            continue
        post = y == year + 1
        label = year if post else y
        name = f"{year}-after" if post else str(y)
        frame_lib.encode(sub, limits, box, out_dir / "replay" / f"{name}.webp")
        if post:
            win = grid.window_for_bounds((box.minx, box.miny, box.maxx, box.maxy))
            sub_grid = grid.window_grid(win)
            r0, c0 = int(win.row_off), int(win.col_off)
            mask = post_lake[r0 : r0 + int(win.height), c0 : c0 + int(win.width)]
            geom = unary_union(polygons(mask, sub_grid)) if mask.any() else None
            area: float | None = area_after
            quality = "good"
        else:
            geom = geom_by_year.get(y)
            raw_area = group.area_km2.get(y) if y in group.index else None
            area = None if raw_area is None or pd.isna(raw_area) else float(raw_area)
            quality = str(group.quality.get(y, "missing"))
        frames.append(
            S.Frame(
                year=label,
                sensor=cast(S.Sensor, sensor),
                url=f"replay/{name}.webp",
                area_km2=area,
                quality=cast(Quality, quality),
                outline_path=frame_lib.svg_path(geom, box) if geom is not None else None,
                label=f"After {event.day} {event:%b} {event.year}" if post else None,
            )
        )
    return frames, box.aspect


def _comparisons(
    cmp: dict[str, Any],
    scenario: FloodScenario,
    area_before: float,
    area_after: float | None,
    ref: ReplayReference,
) -> list[S.ReplayComparison]:
    rows = []
    if ref.area_before_km2 is not None:
        rows.append(
            S.ReplayComparison(
                metric="Lake area before the outburst",
                simulated=area_before,
                observed=ref.area_before_km2,
                unit="km²",
                note=f"Moraine's last pre-event season against {ref.area_source}.",
            )
        )
    if ref.area_after_km2 is not None:
        rows.append(
            S.ReplayComparison(
                metric="Lake area after the outburst",
                simulated=area_after,
                observed=ref.area_after_km2,
                unit="km²",
                note="Moraine's first post-event looks. Most of the water left by the level dropping, not the shore retreating.",
            )
        )
    rows += [
        S.ReplayComparison(
            metric="Wave travel time to Chungthang",
            simulated=cmp["chungthang_peak_travel_min"],
            observed=ref.travel_time_min,
            unit="min",
            note=f"Peak at the breach to peak at Chungthang, {cmp['chungthang_distance_km']:.0f} km downstream. Observed: {ref.travel_time_source}.",
        ),
        S.ReplayComparison(
            metric="Scar inside the simulated inundation",
            simulated=None if cmp["scar_within_simulated"] is None else 100 * cmp["scar_within_simulated"],
            observed=None,
            unit="%",
            note="Share of the mapped flood scar (beyond seasonal change) that the simulated inundation covers.",
        ),
        S.ReplayComparison(
            metric="Reach of the flood",
            simulated=cmp["simulated_reach_km"],
            observed=cmp["observed_reach_km"],
            unit="km",
            note="Furthest point along the path with mapped scar. Both are capped where the path leaves the study area at the plains.",
        ),
        S.ReplayComparison(
            metric="Water released (simulated)",
            simulated=scenario.released_m3 / 1e6,
            observed=None,
            unit="million m³",
            note="60% of the volume estimated from area. Published estimates put the real release at about half the lake's volume.",
        ),
        S.ReplayComparison(
            metric="Peak discharge at Chungthang (simulated)",
            simulated=cmp["chungthang_peak_m3s"],
            observed=None,
            unit="m³/s",
            note=f"Central estimate; at the breach the empirical range is {scenario.peak.low:,.0f}–{scenario.peak.high:,.0f} m³/s.",
        ),
    ]
    return rows


def _findings(
    name: str,
    rank: int,
    total: int,
    tier: str,
    before: float,
    after: float | None,
    cmp: dict[str, Any],
    scenario: FloodScenario,
    ref: ReplayReference,
) -> list[str]:
    tier_label = tier.replace("_", " ")
    if tier == "insufficient_data":
        out = [
            f"With data up to the cutoff, {name} scored the {_ordinal(rank)}-highest risk of {total} lakes, but too few well-observed "
            "years to judge its growth, so it was flagged for insufficient data rather than given a tier."
        ]
    else:
        out = [f"With data up to the cutoff, {name} ranked {rank} of {total} lakes ({tier_label} risk)."]
    if after is not None:
        line = f"Moraine measured the lake at {before:.2f} km² before the event and {after:.2f} km² after it"
        if ref.area_before_km2 is not None and ref.area_after_km2 is not None:
            line += f", against {ref.area_before_km2:.2f} and {ref.area_after_km2:.2f} km² on Planet imagery"
        out.append(line + ". The outline barely moved: most of the water left by the level dropping.")
    if cmp["chungthang_peak_travel_min"] is not None:
        out.append(
            f"The simulated flood peak takes {cmp['chungthang_peak_travel_min']:.0f} min to travel the {cmp['chungthang_distance_km']:.0f} km to Chungthang"
            + (f", against about {ref.travel_time_min:.0f} min reported." if ref.travel_time_min else ".")
        )
    if cmp["scar_within_simulated"] is not None:
        out.append(
            f"{100 * cmp['scar_within_simulated']:.0f}% of the flood scar mapped from Sentinel-2 (beyond seasonal change) lies inside the simulated inundation."
        )
    out.append(
        f"The blind scenario released {scenario.released_m3 / 1e6:.0f} million m³; published estimates put the real release at about half the lake's volume."
    )
    out.append(
        "The trigger, a slope failure into the lake, is not predictable from lake area: the replay tests ranking and flood path, not timing."
    )
    return out


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
