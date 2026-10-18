"""Lake mapping accuracy against independent published inventories.

* Kumar and Vijay (2025): median outlines for 2016-17 and 2022-24 (Sentinel-2 + Landsat).
  The 2022-24 period contains the South Lhonak outburst, so that lake is excluded there.
* Hi-MAG (Chen et al. 2021): annual Landsat outlines 2008-2017.

Both classifiers (rules baseline and gradient-boosted trees) are scored where outputs exist.
Writes experiments/reports/mapping.json.

    python experiments/evaluate_mapping.py
"""

from __future__ import annotations

import json
import warnings
from datetime import UTC, datetime

import geopandas as gpd
from pyproj import Transformer
from shapely.geometry import Point

from moraine.config import load_region
from moraine.evaluation import compare
from moraine.log import setup_logging
from moraine.paths import REPORTS_DIR
from moraine.pipeline.water import output_path
from moraine.references import load_himag, load_kumar_vijay

warnings.filterwarnings("ignore")


def available(region, method: str, years: list[int]) -> bool:  # type: ignore[no-untyped-def]
    return all(output_path(region, method, "landsat", y).exists() for y in years)


def main() -> None:
    setup_logging()
    region = load_region("sikkim")
    replay_pt = Point(
        *Transformer.from_crs("EPSG:4326", region.crs, always_xy=True).transform(
            region.replay.lake_lon, region.replay.lake_lat
        )
    )  # type: ignore[union-attr]

    kv16 = load_kumar_vijay("2016_2017", region.mapping_bbox)
    kv22 = load_kumar_vijay("2022_2024", region.mapping_bbox).to_crs(region.crs)
    kv22 = kv22[~kv22.geometry.buffer(200).contains(replay_pt)]  # the lake that burst mid-period
    himag = load_himag(region.mapping_bbox)

    report: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "region": region.name,
        "results": [],
    }
    for method in ("rules", "gbm"):
        for label, ref, years in (
            ("Kumar & Vijay 2016-17", kv16, [2016, 2017]),
            ("Kumar & Vijay 2022-24", kv22, [2022, 2023, 2024]),
        ):
            if available(region, method, years):
                res = compare(region, method, years, ref)
                res["reference"] = label
                report["results"].append(res)  # type: ignore[union-attr]
        if method == "gbm":
            for year in range(2008, 2018):
                if available(region, method, [year]):
                    ref = gpd.GeoDataFrame(himag[himag.year == year], crs=himag.crs)
                    res = compare(region, method, [year], ref)
                    res["reference"] = f"Hi-MAG {year}"
                    report["results"].append(res)  # type: ignore[union-attr]
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "mapping.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    for r in report["results"]:  # type: ignore[union-attr]
        px, lk = r["pixel"], r["lakes"]
        print(
            f"{r['method']:5s} {r['reference']:22s} F1 {px['f1']:.3f} IoU {px['iou']:.3f} detect {lk['detection_rate']:.2f} area bias {lk['area'].get('median_rel_error', float('nan')):+.3f}"
        )


if __name__ == "__main__":
    main()
