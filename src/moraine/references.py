"""Published reference datasets: download once, verify checksums, load as GeoDataFrames.

Every dataset is pinned to a Zenodo record and a list of files; the MD5 checksums come from
Zenodo's API, so a corrupted or changed download is caught instead of silently used.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
from shapely.geometry import box

from moraine.log import get_logger
from moraine.paths import references_dir

log = get_logger(__name__)

ZENODO_API = "https://zenodo.org/api/records/{record}"


@dataclass(frozen=True)
class Reference:
    key: str
    record: str
    files: tuple[str, ...]
    citation: str
    licence: str = "CC BY 4.0"

    @property
    def directory(self) -> Path:
        path = references_dir() / self.key
        path.mkdir(parents=True, exist_ok=True)
        return path


REFERENCES: dict[str, Reference] = {
    ref.key: ref
    for ref in (
        Reference(
            key="glo_nepal",
            record="19370146",
            files=("S2_20172024_NTB_GLOID_v1.02.gpkg", "README.md"),
            citation="Rawlins, Watson et al. (2026). Glacial Lake Observatory (GLO), ESSD 18, 5143.",
        ),
        Reference(
            key="hma_kumar_vijay",
            record="17948783",
            files=tuple(
                f"Glacial_lakes_{period}_median.{ext}"
                for period in ("2016_2017", "2022_2024")
                for ext in ("shp", "shx", "dbf", "prj", "cpg")
            ),
            citation="Kumar, R. and Vijay, S. (2025). Inventory of glacial lakes in High Mountain Asia, 2016-17 and 2022-24.",
        ),
        Reference(
            key="himag",
            record="4275164",
            files=("Hi-MAG database.zip",),
            citation="Chen, F., Zhang, M., Guo, H. et al. (2021). Annual 30 m dataset for glacial lakes in High Mountain Asia 2008-2017, ESSD 13, 741.",
        ),
        Reference(
            key="glof_db",
            record="7924369",
            files=("glofdatabase_V3-1.ods", "Parameter_Readme.ods"),
            citation="Lützow, N., Veh, G. and Korup, O. (2023). A global database of historic glacier lake outburst floods, ESSD 15, 2983.",
        ),
    )
}


def _md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


VERIFIED = ".verified.json"


def fetch(key: str, *, force: bool = False) -> Path:
    """Download every file of a reference dataset (if needed) and return its directory.

    Checksums verified on download are recorded next to the files, so later calls work offline
    and only rehash, never re-query Zenodo.
    """
    ref = REFERENCES[key]
    record_path = ref.directory / VERIFIED
    if not force and record_path.exists():
        verified = json.loads(record_path.read_text(encoding="utf-8"))
        if verified.get("record") == ref.record and all(
            (ref.directory / name).exists() and verified["md5"].get(name) == _md5(ref.directory / name)
            for name in ref.files
        ):
            return ref.directory
    response = httpx.get(ZENODO_API.format(record=ref.record), timeout=60)
    if response.is_redirect:
        # Zenodo redirects superseded versions; stay on the pinned version and say so.
        raise RuntimeError(
            f"Zenodo record {ref.record} for {key} redirects to {response.headers.get('location')}; update the pin"
        )
    meta = response.raise_for_status().json()
    remote = {f["key"]: f for f in meta["files"]}
    for name in ref.files:
        if name not in remote:
            raise FileNotFoundError(f"{name} is not in Zenodo record {ref.record}")
        entry = remote[name]
        expected = entry["checksum"].removeprefix("md5:")
        target = ref.directory / name
        if target.exists() and not force and _md5(target) == expected:
            continue
        log.info("Downloading %s/%s (%.1f MB)", key, name, entry["size"] / 1e6)
        tmp = target.with_suffix(target.suffix + ".part")
        with httpx.stream("GET", entry["links"]["self"], timeout=120, follow_redirects=True) as response:
            response.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in response.iter_bytes(1 << 20):
                    fh.write(chunk)
        if (actual := _md5(tmp)) != expected:
            tmp.unlink()
            raise OSError(f"checksum mismatch for {name}: expected {expected}, got {actual}")
        tmp.replace(target)
        if target.suffix == ".zip":
            with zipfile.ZipFile(target) as zf:
                zf.extractall(ref.directory / target.stem)
    md5s = {name: remote[name]["checksum"].removeprefix("md5:") for name in ref.files}
    record_path.write_text(json.dumps({"record": ref.record, "md5": md5s}, indent=1), encoding="utf-8")
    return ref.directory


# -- loaders --------------------------------------------------------------------------------


def _clip(gdf: gpd.GeoDataFrame, bbox: tuple[float, float, float, float] | None) -> gpd.GeoDataFrame:
    if bbox is None:
        return gdf
    region = gpd.GeoSeries([box(*bbox)], crs="EPSG:4326").to_crs(gdf.crs).iloc[0]
    return gdf[gdf.intersects(region)].copy()


def load_kumar_vijay(period: str, bbox: tuple[float, float, float, float] | None = None) -> gpd.GeoDataFrame:
    """Median lake outlines for ``period`` ('2016_2017' or '2022_2024')."""
    directory = fetch("hma_kumar_vijay")
    gdf = gpd.read_file(
        directory / f"Glacial_lakes_{period}_median.shp",
        bbox=_bbox_in_crs(directory / f"Glacial_lakes_{period}_median.prj", bbox),
    )
    return _clip(gdf, bbox)


def load_glo_nepal(bbox: tuple[float, float, float, float] | None = None) -> gpd.GeoDataFrame:
    """Glacial Lake Observatory yearly Sentinel-2 outlines (Nepal and transboundary catchments)."""
    directory = fetch("glo_nepal")
    gdf = gpd.read_file(directory / "S2_20172024_NTB_GLOID_v1.02.gpkg")
    return _clip(gdf, bbox)


def load_himag(bbox: tuple[float, float, float, float] | None = None) -> gpd.GeoDataFrame:
    """Hi-MAG annual outlines 2008-2017, one layer per year, concatenated with a ``year`` column."""
    directory = fetch("himag")
    frames = []
    for shp in sorted(directory.rglob("*.shp")):
        year = next((int(tok) for tok in _tokens(shp.stem) if tok.isdigit() and 2000 < int(tok) < 2030), None)
        if year is None:
            continue
        gdf = gpd.read_file(shp)
        gdf = _clip(gdf, bbox)
        gdf["year"] = year
        frames.append(gdf)
    if not frames:
        raise FileNotFoundError("no yearly Hi-MAG shapefiles found")
    crs = frames[0].crs
    return gpd.GeoDataFrame(pd.concat([f.to_crs(crs) for f in frames], ignore_index=True), crs=crs)


def load_glof_events() -> pd.DataFrame:
    """Historic GLOF database v3.1: all regional sheets, with a ``sheet`` column."""
    directory = fetch("glof_db")
    sheets = pd.read_excel(directory / "glofdatabase_V3-1.ods", engine="odf", sheet_name=None)
    frames = [df.assign(sheet=name) for name, df in sheets.items()]
    return pd.concat(frames, ignore_index=True)


def _tokens(stem: str) -> list[str]:
    for sep in "-. ":
        stem = stem.replace(sep, "_")
    return [t for t in stem.split("_") if t]


def _bbox_in_crs(
    prj: Path, bbox: tuple[float, float, float, float] | None
) -> tuple[float, float, float, float] | None:
    """Translate a WGS84 bbox into the CRS of a shapefile for a fast filtered read."""
    if bbox is None or not prj.exists():
        return None
    from pyproj import CRS

    crs = CRS.from_wkt(prj.read_text())
    return tuple(gpd.GeoSeries([box(*bbox)], crs="EPSG:4326").to_crs(crs).total_bounds)
