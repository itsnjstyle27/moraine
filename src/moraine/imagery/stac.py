"""Scene search and selection on the Planetary Computer STAC API.

STAC items are tiles (one Landsat WRS row, one Sentinel-2 MGRS tile). Items captured on the same
pass (same day, same orbit) are grouped into an *acquisition* and mosaicked, so overlapping
tiles never count as two independent looks at the same pixel.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pystac
import pystac_client

from moraine.imagery.sensors import Sensor

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"

# Landsat 7's scan-line corrector failed on 31 May 2003: later scenes have wedge-shaped gaps.
L7_SLC_OFF = datetime(2003, 5, 31)

_KEEP_PROPERTIES = (
    "platform",
    "eo:cloud_cover",
    "view:sun_azimuth",
    "view:sun_elevation",
    "s2:mean_solar_azimuth",
    "s2:mean_solar_zenith",
    "s2:processing_baseline",
    "s2:mgrs_tile",
    "sat:relative_orbit",
    "landsat:wrs_path",
    "landsat:wrs_row",
)


@dataclass
class Tile:
    """One STAC item, reduced to what the pipeline needs."""

    id: str
    datetime: str
    properties: dict[str, Any]
    assets: dict[str, str]  # asset key -> unsigned href

    @classmethod
    def from_item(cls, item: pystac.Item) -> Tile:
        props = {k: item.properties[k] for k in _KEEP_PROPERTIES if k in item.properties}
        dt = item.datetime.isoformat() if item.datetime else str(item.properties.get("datetime"))
        return cls(
            id=item.id, datetime=dt, properties=props, assets={k: a.href for k, a in item.assets.items()}
        )


@dataclass
class Acquisition:
    """All tiles from one satellite pass over the region."""

    id: str
    sensor: str
    platform: str
    date: str
    tiles: list[Tile]
    sun_azimuth: float
    sun_elevation: float
    scene_cloud: float
    usable_fraction: float | None = None  # clear share of the area of interest (QA screening)
    clear_in_footprint: float | None = None  # clear share of the part of the area it covers
    score: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def year(self) -> int:
        return int(self.date[:4])

    @property
    def slc_off(self) -> bool:
        return self.platform == "landsat-7" and datetime.fromisoformat(self.date) > L7_SLC_OFF


def _sun_angles(tile: Tile) -> tuple[float, float]:
    p = tile.properties
    if "view:sun_azimuth" in p:
        return float(p["view:sun_azimuth"]), float(p["view:sun_elevation"])
    return float(p["s2:mean_solar_azimuth"]), 90.0 - float(p["s2:mean_solar_zenith"])


def _pass_key(tile: Tile, sensor: Sensor) -> str:
    day = tile.datetime[:10]
    if sensor.name == "landsat":
        return f"{tile.properties.get('platform')}_{day}_p{tile.properties.get('landsat:wrs_path')}"
    return f"{tile.properties.get('platform')}_{day}_r{tile.properties.get('sat:relative_orbit')}"


def search_acquisitions(
    sensor: Sensor,
    bbox: tuple[float, float, float, float],
    interval: str,
    max_scene_cloud: float,
    client: pystac_client.Client | None = None,
) -> list[Acquisition]:
    client = client or pystac_client.Client.open(STAC_URL)
    search = client.search(
        collections=[sensor.collection],
        bbox=bbox,
        datetime=interval,
        query={"eo:cloud_cover": {"lt": max_scene_cloud}},
    )
    groups: dict[str, list[Tile]] = {}
    for item in search.items():
        if sensor.name == "landsat" and item.properties.get("platform") not in {
            "landsat-4",
            "landsat-5",
            "landsat-7",
            "landsat-8",
            "landsat-9",
        }:
            continue
        tile = Tile.from_item(item)
        groups.setdefault(_pass_key(tile, sensor), []).append(tile)

    acquisitions = []
    for key, tiles in sorted(groups.items()):
        az, el = np.mean([_sun_angles(t) for t in tiles], axis=0)
        acquisitions.append(
            Acquisition(
                id=f"{sensor.name}_{key}",
                sensor=sensor.name,
                platform=str(tiles[0].properties.get("platform")),
                date=tiles[0].datetime[:10],
                tiles=tiles,
                sun_azimuth=float(az),
                sun_elevation=float(el),
                scene_cloud=float(np.mean([t.properties.get("eo:cloud_cover", 100) for t in tiles])),
            )
        )
    return acquisitions


def save_acquisitions(path: Path, acquisitions: list[Acquisition]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(a) for a in acquisitions], indent=1), encoding="utf-8")


def load_acquisitions(path: Path) -> list[Acquisition]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for entry in raw:
        entry["tiles"] = [Tile(**t) for t in entry["tiles"]]
        out.append(Acquisition(**entry))
    return out
