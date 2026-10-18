"""What lies downstream: building footprints and OpenStreetMap features in the flood area.

* Buildings: Microsoft Global ML Building Footprints (ODbL), the India partitions on the
  Planetary Computer that intersect the region's flood box.
* Settlements, roads, bridges, dams and hydropower plants: OpenStreetMap through the Overpass
  API (ODbL).

Both are downloaded once per region and cached as GeoPackages.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
import planetary_computer
import pystac_client
from shapely.geometry import LineString, Point, box

from moraine.config import RegionConfig
from moraine.imagery.stac import STAC_URL
from moraine.log import get_logger

log = get_logger(__name__)

OVERPASS_URLS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
BUILDINGS_COUNTRIES = ("India",)


def buildings(region: RegionConfig, *, force: bool = False) -> gpd.GeoDataFrame:
    """Building footprints (as centroids with footprint area) inside the flood box."""
    path = region.paths.exposure / "buildings.gpkg"
    if path.exists() and not force:
        return gpd.read_file(path)
    client = pystac_client.Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)
    items = [
        it
        for it in client.search(collections=["ms-buildings"], bbox=region.flood_bbox).items()
        if it.properties.get("msbuildings:quadkey")
        and it.properties.get("msbuildings:region") in BUILDINGS_COUNTRIES
    ]
    area = box(*region.flood_bbox)
    frames = []
    for item in items:
        asset = item.assets["data"]
        log.info("Reading building footprints %s", item.id)
        gdf = gpd.read_parquet(asset.href, storage_options=asset.extra_fields["table:storage_options"])
        gdf = gdf.set_crs("EPSG:4326", allow_override=True)
        gdf = gdf[gdf.intersects(area)]
        frames.append(gdf[["geometry"]])
    if not frames:
        out = gpd.GeoDataFrame({"footprint_m2": []}, geometry=[], crs=region.crs)
    else:
        merged = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs="EPSG:4326").to_crs(region.crs)
        out = gpd.GeoDataFrame(
            {"footprint_m2": merged.geometry.area.round(1)}, geometry=merged.geometry.centroid, crs=region.crs
        )
    out.to_file(path, driver="GPKG")
    log.info("%d buildings in the flood box", len(out))
    return out


def _overpass(query: str) -> dict:
    last_error: Exception | None = None
    for attempt in range(3):
        for url in OVERPASS_URLS:
            try:
                response = httpx.post(
                    url,
                    data={"data": query},
                    timeout=180,
                    headers={"User-Agent": "moraine-glacial-lakes/0.1"},
                )
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                last_error = exc
                log.warning("Overpass %s failed (%s)", url, exc)
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Overpass unavailable: {last_error}")


def osm_features(region: RegionConfig, *, force: bool = False) -> gpd.GeoDataFrame:
    """Settlements, roads, bridges, dams and hydropower from OpenStreetMap, one GeoDataFrame
    with a ``kind`` column: town, village, road, bridge, dam, hydropower."""
    path = region.paths.exposure / "osm.gpkg"
    if path.exists() and not force:
        return gpd.read_file(path)
    w, s, e, n = region.flood_bbox
    bb = f"{s},{w},{n},{e}"
    query = f"""
[out:json][timeout:170];
(
  node["place"~"^(city|town|village|hamlet)$"]({bb});
  way["highway"~"^(trunk|primary|secondary|tertiary|unclassified|residential|track)$"]({bb});
  way["bridge"="yes"]["highway"]({bb});
  nwr["power"="plant"]["plant:source"="hydro"]({bb});
  nwr["power"="generator"]["generator:source"="hydro"]({bb});
  nwr["waterway"="dam"]({bb});
);
out geom tags;
"""
    data = _overpass(query)
    rows = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        if el["type"] == "node":
            geom = Point(el["lon"], el["lat"])
        elif "geometry" in el:
            coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if len(coords) < 2:
                continue
            geom = LineString(coords)
        elif "bounds" in el:
            b = el["bounds"]
            geom = Point((b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2)
        else:
            continue
        if "place" in tags:
            kind = "town" if tags["place"] in ("city", "town") else "village"
        elif tags.get("power") in ("plant", "generator"):
            kind = "hydropower"
        elif tags.get("waterway") == "dam":
            kind = "dam"
        elif tags.get("bridge") == "yes":
            kind = "bridge"
        else:
            kind = "road"
        name = tags.get("name:en") or tags.get("name")
        rows.append(
            {
                "osm_id": f"{el['type']}/{el['id']}",
                "kind": kind,
                "name": name,
                "highway": tags.get("highway"),
                "geometry": geom,
            }
        )
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326").to_crs(region.crs)
    gdf.to_file(path, driver="GPKG")
    log.info("OSM features: %s", gdf.kind.value_counts().to_dict())
    return gdf


def lake_names(region: RegionConfig, *, force: bool = False) -> gpd.GeoDataFrame:
    """Named water bodies from OpenStreetMap in the mapping box (points at their centres)."""
    path = region.paths.exposure / "lake_names.gpkg"
    if path.exists() and not force:
        return gpd.read_file(path)
    w, s, e, n = region.mapping_bbox
    bb = f"{s},{w},{n},{e}"
    query = f"""
[out:json][timeout:120];
(
  nwr["natural"="water"]["name"]({bb});
  nwr["water"="lake"]["name"]({bb});
);
out center tags;
"""
    rows = []
    for el in _overpass(query).get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name:en") or tags.get("name")
        centre = el.get("center") or ({"lat": el["lat"], "lon": el["lon"]} if "lat" in el else None)
        if not name or not centre:
            continue
        rows.append({"name": name, "geometry": Point(centre["lon"], centre["lat"])})
    gdf = (
        gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326").to_crs(region.crs)
        if rows
        else gpd.GeoDataFrame({"name": []}, geometry=[], crs=region.crs)
    )
    gdf.to_file(path, driver="GPKG")
    log.info("%d named water bodies", len(gdf))
    return gdf


def cache_paths(region: RegionConfig) -> dict[str, Path]:
    return {"buildings": region.paths.exposure / "buildings.gpkg", "osm": region.paths.exposure / "osm.gpkg"}
