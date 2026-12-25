"""Stage: export pipeline results as the web app's data under ``web/public/data``.

Every JSON document is validated against the pydantic contract in ``moraine.export.schema``
before it is written, so a pipeline change that breaks the app fails here, not in the browser.

Layout::

    manifest.json                 region, headline numbers, tier counts, attributions
    lakes.geojson                 latest outline of every lake, properties = LakeSummary
    lakes/<id>.json               LakeDetail: series, trend, hazard factors, flood, frames
    lakes/<id>.outlines.geojson   yearly outlines
    flood/<id>.geojson            flow path, inundation and arrival points
    frames/<id>/<year>.webp       time-lapse frames
    changes.json                  notable changes
    replay.json                   South Lhonak replay (written by the replay stage)
    validation.json               metrics from experiments/reports
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from pydantic import BaseModel

from moraine import __version__, hazard
from moraine.config import RegionConfig
from moraine.export import frames as frame_lib
from moraine.export import schema as S
from moraine.log import get_logger
from moraine.paths import REPORTS_DIR, WEB_DATA_DIR
from moraine.pipeline import assess as assess_stage
from moraine.pipeline import lakes as lakes_stage
from moraine.pipeline import series as series_stage
from moraine.pipeline.scenes import load_selection, sensors_for_year
from moraine.pipeline.water import rgb_path

log = get_logger(__name__)

EARLY_EPOCH = (1988, 1997)
RECENT_EPOCH = (2021, 2025)
NEW_LAKE_MIN_KM2 = 0.02
RAPID_GROWTH_PCT_DECADE = 30.0
COORD_DIGITS = 5

ATTRIBUTIONS = [
    S.Attribution(
        name="Landsat Collection 2 Level-2",
        role="Imagery 1988 to now",
        citation="U.S. Geological Survey, via Microsoft Planetary Computer",
        licence="Public domain",
        url="https://www.usgs.gov/landsat-missions",
    ),
    S.Attribution(
        name="Sentinel-2 L2A",
        role="Imagery 2016 to now",
        citation="Contains modified Copernicus Sentinel data, via Microsoft Planetary Computer",
        licence="Copernicus open licence",
        url="https://sentinels.copernicus.eu",
    ),
    S.Attribution(
        name="Copernicus DEM GLO-30",
        role="Terrain, shadows, flood routing",
        citation="© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA",
        licence="Copernicus DEM licence",
        url="https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model",
    ),
    S.Attribution(
        name="ESA WorldCover 2021",
        role="Glacier ice",
        citation="Zanaga, D. et al. (2022). ESA WorldCover 10 m 2021 v200",
        licence="CC BY 4.0",
        url="https://esa-worldcover.org",
    ),
    S.Attribution(
        name="Glacial Lake Observatory",
        role="Training labels (Nepal)",
        citation="Rawlins, L., Watson, C. S. et al. (2026). ESSD 18, 5143",
        licence="CC BY 4.0",
        url="https://doi.org/10.5281/zenodo.17802333",
    ),
    S.Attribution(
        name="HMA glacial lake inventory",
        role="Independent validation",
        citation="Kumar, R. and Vijay, S. (2025). Inventory of glacial lakes in High Mountain Asia, 2016-17 and 2022-24",
        licence="CC BY 4.0",
        url="https://doi.org/10.5281/zenodo.17948783",
    ),
    S.Attribution(
        name="Hi-MAG",
        role="Independent validation (annual)",
        citation="Chen, F., Zhang, M., Guo, H. et al. (2021). ESSD 13, 741",
        licence="CC BY 4.0",
        url="https://doi.org/10.5281/zenodo.4275164",
    ),
    S.Attribution(
        name="Global GLOF database",
        role="Historic outbursts",
        citation="Lützow, N., Veh, G. and Korup, O. (2023). ESSD 15, 2983",
        licence="CC BY 4.0",
        url="https://doi.org/10.5281/zenodo.7924369",
    ),
    S.Attribution(
        name="Microsoft Global ML Building Footprints",
        role="Exposure",
        citation="Microsoft, via Planetary Computer",
        licence="ODbL",
        url="https://github.com/microsoft/GlobalMLBuildingFootprints",
    ),
    S.Attribution(
        name="OpenStreetMap",
        role="Settlements, roads, bridges, hydropower, lake names",
        citation="© OpenStreetMap contributors",
        licence="ODbL",
        url="https://www.openstreetmap.org/copyright",
    ),
]


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


def _round_coords(obj: Any) -> Any:
    if isinstance(obj, float):
        return round(obj, COORD_DIGITS)
    if isinstance(obj, list | tuple):
        return [_round_coords(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _round_coords(v) for k, v in obj.items()}
    return obj


def _geojson(gdf: gpd.GeoDataFrame) -> dict[str, Any]:
    data = json.loads(gdf.to_crs("EPSG:4326").to_json(drop_id=True))
    for feature in data["features"]:
        feature["geometry"] = _round_coords(feature["geometry"])
    return data


def _none(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, np.floating):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


# -- per-lake documents ---------------------------------------------------------------------


def lake_summary(lake_id: str, r: pd.Series, t: pd.Series) -> S.LakeSummary:
    first = _none(t.first_area_km2)
    change = (r.area_km2 - first) / first * 100 if first and first > 0 else None
    slope = _none(t.slope_km2_yr)
    return S.LakeSummary(
        id=lake_id,
        name=_none(r["name"]),
        lon=float(t.lon),
        lat=float(t.lat),
        elevation_m=float(r.elevation_m),
        area_km2=float(r.area_km2),
        area_year=int(r.area_year),
        first_area_km2=first,
        first_year=_none(t.first_year) and int(t.first_year),
        change_pct=change,
        trend_km2_per_decade=None if slope is None else slope * 10,
        trend_significant=bool(t.significant),
        risk_rank=int(r["rank"]),
        risk_score=float(np.clip(r.risk, 0, 1)),
        hazard_score=float(np.clip(r.hazard, 0, 1)),
        exposure_score=float(np.clip(r.exposure, 0, 1)),
        tier=str(r.tier),
        glacier_contact=bool(r.glacier_contact),
        volume_mcm=float(r.volume_mcm),
        buildings_exposed=_none(r.buildings) and int(r.buildings),
        nearest_settlement=_none(r.nearest_settlement),
        first_arrival_min=_none(r.first_arrival_min),
    )


def series_points(group: pd.DataFrame) -> list[S.SeriesPoint]:
    points = []
    for row in group.sort_values("year").itertuples():
        sensors = [s for s in str(row.sensors).split(",") if s]
        points.append(
            S.SeriesPoint(
                year=int(row.year),
                area_km2=_none(row.area_km2),
                area_err_km2=_none(row.area_err_km2),
                observed_share=float(np.clip(row.observed_share, 0, 1)),
                looks=float(row.looks),
                sensors=sensors,
                quality=row.quality,
            )
        )
    return points


def trend_model(t: pd.Series) -> S.Trend | None:
    if _none(t.slope_km2_yr) is None:
        return None
    drainage = [int(y) for y in str(t.drainage_years or "").split(",") if y.strip()]
    return S.Trend(
        slope_km2_per_year=float(t.slope_km2_yr),
        slope_ci=(float(t.slope_low), float(t.slope_high)),
        p_value=float(t.p_value),
        significant=bool(t.significant),
        change_point_year=_none(t.change_point_year) and int(t.change_point_year),
        rate_before=_none(t.rate_before),
        rate_after=_none(t.rate_after),
        drainage_years=drainage,
    )


def hazard_factors(r: pd.Series, risk: pd.DataFrame) -> list[S.HazardFactor]:
    out = []
    for spec in hazard.FACTORS:
        score = float(r[f"score_{spec.key}"])
        column = risk[f"score_{spec.key}"]
        percentile = float((column < score).mean() * 100 + (column == score).mean() * 50)
        out.append(
            S.HazardFactor(
                key=spec.key,
                label=spec.label,
                value=_none(r[f"factor_{spec.key}"]),
                unit=spec.unit,
                score=score,
                weight=spec.weight,
                contribution=spec.weight * score,
                percentile=percentile,
                explanation=spec.explanation,
            )
        )
    return out


ARRIVAL_KINDS = {"town", "village", "dam", "bridge", "hydropower", "road"}


def flood_model(lake_id: str, record: dict[str, Any] | None) -> S.FloodScenario | None:
    if record is None:
        return None
    peak = record["peak"]
    stations = record["stations"]
    arrivals = [
        S.ArrivalPoint(
            name=a["name"],
            kind=a["kind"] if a["kind"] in ARRIVAL_KINDS else "town",
            distance_km=a["chainage_m"] / 1000,
            arrival_min=a["arrival_s"] / 60,
            peak_discharge_m3s=a["peak_m3s"],
            flow_depth_m=a["depth_m"],
            lon=a["lonlat"][0],
            lat=a["lonlat"][1],
        )
        for a in record["arrivals"]
    ]
    v = record["volume_m3"]
    return S.FloodScenario(
        volume_mcm=(v[0] / 1e6, v[1] / 1e6, v[2] / 1e6),
        released_mcm=record["released_m3"] / 1e6,
        peak_discharge_m3s=(peak["low"], peak["central"], peak["high"]),
        path_length_km=stations[-1]["chainage_m"] / 1000 if stations else 0.0,
        reach_km=record["reach_m"] / 1000,
        arrivals=arrivals,
        buildings_exposed=int(record["buildings"]),
        roads_km_exposed=record["roads_m"] / 1000,
        bridges_exposed=int(record["bridges"]),
        hydropower_exposed=int(record["hydropower"]),
        geometry_url=f"flood/{lake_id}.geojson",
    )


def eta_label(minutes: float) -> str:
    """Travel time as "45 min" or "2 h 05 min", rounded once so it never reads "1 h 60 min"."""
    total = round(minutes)
    return f"{total} min" if total < 60 else f"{total // 60} h {total % 60:02d} min"


def flood_geojson(
    region: RegionConfig, lake_id: str, record: dict[str, Any], method: str, tag: str = ""
) -> dict[str, Any]:
    """Path and inundation, plus one point per arrival with a ready-made ETA label."""
    data = json.loads(
        assess_stage.flood_geojson_path(region, lake_id, method, tag).read_text(encoding="utf-8")
    )
    for feature in data["features"]:
        feature["geometry"] = _round_coords(feature["geometry"])
    for a in record["arrivals"]:
        data["features"].append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": list(a["lonlat"])},
                "properties": {
                    "kind": "arrival",
                    "name": a["name"],
                    "asset": a["kind"],
                    "eta": eta_label(a["arrival_s"] / 60),
                    "arrival_min": round(a["arrival_s"] / 60, 1),
                },
            }
        )
    return data


def make_frames(
    lake_id: str,
    geom_by_year: dict[int, Any],
    latest_geom: Any,
    group: pd.DataFrame,
    composites: frame_lib.CompositeCache,
    out_dir: Path,
) -> tuple[list[S.Frame], float]:
    box = frame_lib.frame_box(latest_geom)
    frames: list[S.Frame] = []
    limits = None
    rows = group.sort_values("year")
    # Fix the colour stretch on the latest usable frame, so every year shares it.
    for row in rows[::-1].itertuples():
        sensor = "sentinel2" if row.year >= 2016 else "landsat"
        got = composites.get(sensor, int(row.year))
        if got is None:
            continue
        sub = frame_lib.crop(got[0], got[1], box)
        if sub is not None:
            limits = frame_lib.stretch_limits(sub)
            break
    if limits is None:
        return [], box.aspect
    for row in rows.itertuples():
        if row.quality == "missing":
            continue
        year = int(row.year)
        for sensor in ["sentinel2", "landsat"] if year >= 2016 else ["landsat"]:
            got = composites.get(sensor, year)
            if got is None:
                continue
            sub = frame_lib.crop(got[0], got[1], box)
            if sub is None:
                continue
            path = out_dir / "frames" / lake_id / f"{year}.webp"
            frame_lib.encode(sub, limits, box, path)
            geom = geom_by_year.get(year)
            frames.append(
                S.Frame(
                    year=year,
                    sensor=sensor,
                    url=f"frames/{lake_id}/{year}.webp",
                    area_km2=_none(row.area_km2),
                    quality=row.quality,
                    outline_path=frame_lib.svg_path(geom, box) if geom is not None else None,
                )
            )
            break
    return frames, box.aspect


# -- region documents ----------------------------------------------------------------------


def _epoch_median(series: pd.DataFrame, epoch: tuple[int, int]) -> pd.Series:
    sel = series[(series.year >= epoch[0]) & (series.year <= epoch[1]) & (series.quality == "good")]
    return sel.groupby("lake_id").area_km2.median()


def headline_stats(
    region: RegionConfig, risk: pd.DataFrame, trends: pd.DataFrame, series: pd.DataFrame, method: str
) -> S.HeadlineStats:
    early = _epoch_median(series[series.lake_id.isin(risk.index)], EARLY_EPOCH)
    recent = _epoch_median(series[series.lake_id.isin(risk.index)], RECENT_EPOCH)
    both = early.index.intersection(recent.index)
    change = None
    if len(both) and early[both].sum() > 0:
        change = float((recent[both].sum() - early[both].sum()) / early[both].sum() * 100)
    new_lakes = int(((early[both] == 0) & (recent[both] >= NEW_LAKE_MIN_KM2)).sum())
    t = trends.loc[trends.index.intersection(risk.index)]
    acquisitions = sum(len(load_selection(region, s, y)) for y in region.years for s in sensors_for_year(y))
    return S.HeadlineStats(
        lakes=len(risk),
        lakes_growing=int(((t.slope_km2_yr > 0) & t.significant).sum()),
        lakes_shrinking=int(((t.slope_km2_yr < 0) & t.significant).sum()),
        total_area_km2=float(risk.area_km2.sum()),
        epoch_change_pct=change,
        early_epoch=EARLY_EPOCH,
        recent_epoch=RECENT_EPOCH,
        new_lakes=new_lakes,
        acquisitions=acquisitions,
        years_observed=int(series.year.nunique()),
    )


def changes_feed(
    risk: pd.DataFrame, trends: pd.DataFrame, series: pd.DataFrame, region: RegionConfig
) -> S.ChangesFeed:
    events: list[S.ChangeEvent] = []
    early = _epoch_median(series, EARLY_EPOCH)
    for lake_id, r in risk.iterrows():
        t = trends.loc[lake_id]
        name = _none(r["name"])
        tier = str(r.tier)
        group = series[(series.lake_id == lake_id) & (series.quality == "good")].sort_values("year")
        if lake_id in early.index and early[lake_id] == 0 and r.area_km2 >= NEW_LAKE_MIN_KM2:
            present = group[group.area_km2 > 0]
            if len(present):
                events.append(
                    S.ChangeEvent(
                        lake_id=lake_id,
                        lake_name=name,
                        kind="new_lake",
                        year=int(present.year.iloc[0]),
                        magnitude=float(r.area_km2),
                        unit="km²",
                        tier=tier,
                        description=f"Absent in {EARLY_EPOCH[0]}-{EARLY_EPOCH[1]}; first seen in {int(present.year.iloc[0])}, now {r.area_km2:.3f} km².",
                    )
                )
        growth = _none(r.growth_pct_decade)
        if growth is not None and growth >= RAPID_GROWTH_PCT_DECADE and bool(t.significant):
            events.append(
                S.ChangeEvent(
                    lake_id=lake_id,
                    lake_name=name,
                    kind="rapid_growth",
                    year=int(r.area_year),
                    magnitude=float(growth),
                    unit="% per decade",
                    tier=tier,
                    description=f"Growing {growth:.0f}% per decade (significant trend).",
                )
            )
        for year in [int(y) for y in str(t.drainage_years or "").split(",") if y.strip()]:
            before = group[group.year < year].area_km2
            after = group[group.year == year].area_km2
            drop = float(before.iloc[-1] - after.iloc[0]) if len(before) and len(after) else 0.0
            events.append(
                S.ChangeEvent(
                    lake_id=lake_id,
                    lake_name=name,
                    kind="drainage",
                    year=year,
                    magnitude=drop,
                    unit="km² lost",
                    tier=tier,
                    description=f"Lost {drop:.3f} km² between consecutive observations: a possible outburst or drainage event.",
                )
            )
        rb, ra = _none(t.rate_before), _none(t.rate_after)
        if (
            _none(t.change_point_year) is not None
            and ra is not None
            and ra > 0.002
            and (rb is None or ra > 2 * max(rb, 0))
        ):
            events.append(
                S.ChangeEvent(
                    lake_id=lake_id,
                    lake_name=name,
                    kind="accelerating",
                    year=int(t.change_point_year),
                    magnitude=float(ra * 10),
                    unit="km² per decade",
                    tier=tier,
                    description=f"Growth sped up around {int(t.change_point_year)}: {(rb or 0) * 10:.3f} → {ra * 10:.3f} km² per decade.",
                )
            )
    events.sort(key=lambda e: (-e.year, e.tier != "very_high", e.tier != "high", -e.magnitude))
    return S.ChangesFeed(generated_at=datetime.now(UTC), latest_year=region.last_year, events=events)


def validation_doc() -> S.Validation | None:
    path = REPORTS_DIR / "validation.json"
    if not path.exists():
        return None
    return S.Validation.model_validate_json(path.read_text(encoding="utf-8"))


# -- main ----------------------------------------------------------------------------------


def run(
    region: RegionConfig, *, method: str = "gbm", frames_top: int = 60, out_dir: Path = WEB_DATA_DIR
) -> None:
    risk = assess_stage.load(region, method)
    series, trends = series_stage.load(region, method)
    outlines = lakes_stage.load_outlines(region, method)
    latest = assess_stage.latest_outlines(outlines, series).set_index("lake_id")
    risk = risk[risk.index.isin(trends.index) & risk.index.isin(latest.index)]

    for sub in ("lakes", "flood", "frames"):
        shutil.rmtree(out_dir / sub, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # lakes.geojson
    summaries = {lake_id: lake_summary(lake_id, r, trends.loc[lake_id]) for lake_id, r in risk.iterrows()}
    geoms = latest.loc[risk.index, "geometry"].map(frame_lib.display_outline)
    gdf = gpd.GeoDataFrame(
        [_dump(s) for s in summaries.values()], geometry=list(geoms.values), crs=region.crs
    )
    _write_json(out_dir / "lakes.geojson", _geojson(gdf))

    # Time-lapse frames for the top-ranked and all named lakes.
    composite_paths = {(s, y): rgb_path(region, s, y) for y in region.years for s in sensors_for_year(y)}
    composites = frame_lib.CompositeCache(composite_paths)
    framed = set(risk.index[:frames_top]) | set(risk.index[risk["name"].notna()])

    # iter(): a GroupBy has a .keys attribute (the grouping column), which dict() would call.
    outlines_by_lake = dict(iter(outlines.groupby("lake_id")))
    series_by_lake = dict(iter(series.groupby("lake_id")))
    for n, (lake_id, r) in enumerate(risk.iterrows(), start=1):
        t = trends.loc[lake_id]
        lake_outlines = outlines_by_lake.get(lake_id, outlines.iloc[0:0])
        group = series_by_lake[lake_id]
        # Trust the risk table, not the file: an earlier run may have left one behind.
        record = assess_stage.flood_record(region, lake_id, method) if r.has_flood else None
        flood = flood_model(lake_id, record)
        if record is not None:
            _write_json(
                out_dir / "flood" / f"{lake_id}.geojson", flood_geojson(region, lake_id, record, method)
            )
        frames: list[S.Frame] = []
        aspect = 1.0
        if lake_id in framed:
            geom_by_year = dict(zip(lake_outlines.year.astype(int), lake_outlines.geometry, strict=True))
            frames, aspect = make_frames(
                lake_id, geom_by_year, latest.loc[lake_id, "geometry"], group, composites, out_dir
            )
        notes = []
        if record is None:
            notes.append(
                f"No flood scenario: lakes under {assess_stage.MIN_FLOOD_AREA_KM2} km² are not simulated."
            )
        missing = int((group.quality == "missing").sum())
        if missing:
            notes.append(
                f"{missing} of {len(group)} years were not observed clearly enough to measure the area."
            )
        if r.tier == "insufficient_data":
            notes.append(
                f"Fewer than {assess_stage.MIN_GOOD_YEARS} well-observed years: growth cannot be judged."
            )
        detail = S.LakeDetail(
            summary=summaries[lake_id],
            series=series_points(group),
            trend=trend_model(t),
            hazard=hazard_factors(r, risk),
            flood=flood,
            frames=frames,
            frame_aspect=aspect,
            outlines_url=f"lakes/{lake_id}.outlines.geojson",
            notes=notes,
        )
        _write_json(out_dir / "lakes" / f"{lake_id}.json", _dump(detail))
        yearly = gpd.GeoDataFrame(
            {
                "year": lake_outlines.year.astype(int).values,
                "area_km2": (lake_outlines.area_m2 / 1e6).round(4).values,
            },
            geometry=lake_outlines.geometry.map(frame_lib.display_outline).values,
            crs=region.crs,
        )
        _write_json(out_dir / "lakes" / f"{lake_id}.outlines.geojson", _geojson(yearly))
        if n % 50 == 0:
            log.info("Exported %d of %d lakes", n, len(risk))
            composites.clear()

    # Region documents.
    stats = headline_stats(region, risk, trends, series, method)
    tiers = [
        S.TierCount(tier=t, lakes=int((risk.tier == t).sum()))
        for t in ("very_high", "high", "moderate", "low", "insufficient_data")
    ]
    changes = changes_feed(risk, trends, series, region)
    _write_json(out_dir / "changes.json", _dump(changes))
    validation = validation_doc()
    if validation is not None:
        _write_json(out_dir / "validation.json", _dump(validation))
    s = region.season
    manifest = S.Manifest(
        generated_at=datetime.now(UTC),
        pipeline_version=__version__,
        config_hash=region.config_hash(),
        region=S.RegionInfo(
            name=region.name,
            title=region.title,
            mapping_bbox=S.BBox(
                west=region.mapping_bbox[0],
                south=region.mapping_bbox[1],
                east=region.mapping_bbox[2],
                north=region.mapping_bbox[3],
            ),
            flood_bbox=S.BBox(
                west=region.flood_bbox[0],
                south=region.flood_bbox[1],
                east=region.flood_bbox[2],
                north=region.flood_bbox[3],
            ),
            first_year=region.first_year,
            last_year=region.last_year,
            season=f"{_fmt_mmdd(s.start)} – {_fmt_mmdd(s.end)}",
        ),
        stats=stats,
        tiers=tiers,
        has_replay=(out_dir / "replay.json").exists(),
        has_changes=bool(changes.events),
        attributions=ATTRIBUTIONS,
    )
    _write_json(out_dir / "manifest.json", _dump(manifest))
    log.info("Exported %d lakes (%d with time-lapse) to %s", len(risk), len(framed), out_dir)


def _fmt_mmdd(mmdd: str) -> str:
    month, day = (int(p) for p in mmdd.split("-"))
    return f"{day} {datetime(2001, month, 1).strftime('%b')}"
