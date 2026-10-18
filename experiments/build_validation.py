"""Collect experiment reports into experiments/reports/validation.json for the web app.

Reads experiments/reports/mapping.json (evaluate_mapping.py), models/water_gbm.json (training)
and web/public/data/replay.json (moraine replay), whichever exist.

    python experiments/build_validation.py
"""

from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime

from moraine.export import schema as S
from moraine.paths import PROJECT_ROOT, REPORTS_DIR, WEB_DATA_DIR


def _mapping_rows(results: list[dict], method: str, reference: str) -> list[S.MetricRow]:  # type: ignore[type-arg]
    match = [r for r in results if r["method"] == method and r["reference"] == reference]
    if not match:
        return []
    r = match[0]
    px, lk = r["pixel"], r["lakes"]
    rows = [
        S.MetricRow(
            label="Pixel F1",
            value=px["f1"],
            detail=f"precision {px['precision']:.2f}, recall {px['recall']:.2f}",
        ),
        S.MetricRow(label="Pixel IoU", value=px["iou"]),
        S.MetricRow(
            label="Reference lakes detected",
            value=100 * lk["detection_rate"],
            unit="%",
            detail=f"{lk['detected']} of {lk['reference_lakes']}",
        ),
    ]
    for size, row in sorted(
        lk["detection_by_size"].items(), key=lambda kv: float(kv[0].split("-")[0].lstrip(">"))
    ):
        rows.append(
            S.MetricRow(
                label=f"  detected, {size} km²",
                value=100 * row["detection_rate"],
                unit="%",
                detail=f"{row['detected']} of {row['reference_lakes']}",
            )
        )
    area = lk.get("area") or {}
    if area:
        rows.append(
            S.MetricRow(
                label="Median area difference (ours − reference)",
                value=100 * area["median_rel_error"],
                unit="%",
            )
        )
        rows.append(
            S.MetricRow(
                label="Median absolute area difference", value=100 * area["median_abs_rel_error"], unit="%"
            )
        )
    rows.append(
        S.MetricRow(
            label="Our lakes confirmed by the reference",
            value=100 * lk["our_lakes_confirmed"],
            unit="%",
            detail="the rest are missed by the reference or are false detections",
        )
    )
    return rows


def main() -> None:
    sections: list[S.ValidationSection] = []

    mapping_path = REPORTS_DIR / "mapping.json"
    if mapping_path.exists():
        results = json.loads(mapping_path.read_text(encoding="utf-8"))["results"]
        for reference, label in (("Kumar & Vijay 2016-17", "2016–17"), ("Kumar & Vijay 2022-24", "2022–24")):
            rows = _mapping_rows(results, "gbm", reference)
            if rows:
                baseline = _mapping_rows(results, "rules", reference)
                summary = (
                    f"Moraine's lake map for {label} against the independent inventory of Kumar and Vijay (2025), which the model never saw. "
                    "Training used Nepal only."
                )
                if baseline:
                    summary += f" The threshold baseline scores F1 {baseline[0].value:.2f} on the same test."
                sections.append(
                    S.ValidationSection(
                        key=f"kv-{label}",
                        title=f"Lake mapping vs Kumar & Vijay {label}",
                        summary=summary,
                        rows=rows,
                    )
                )
        himag = [r for r in results if r["method"] == "gbm" and r["reference"].startswith("Hi-MAG")]
        if himag:
            f1 = [r["pixel"]["f1"] for r in himag]
            det = [r["lakes"]["detection_rate"] for r in himag]
            bias = [r["lakes"]["area"].get("median_rel_error") for r in himag if r["lakes"].get("area")]
            sections.append(
                S.ValidationSection(
                    key="himag",
                    title="Year-by-year agreement with Hi-MAG (2008–2017)",
                    summary="Each Moraine year against the annual Landsat inventory of Chen et al. (2021): a test of the time series rather than a single snapshot.",
                    rows=[
                        S.MetricRow(label="Years compared", value=len(himag)),
                        S.MetricRow(
                            label="Median pixel F1",
                            value=statistics.median(f1),
                            detail=f"range {min(f1):.2f}–{max(f1):.2f}",
                        ),
                        S.MetricRow(
                            label="Median detection rate", value=100 * statistics.median(det), unit="%"
                        ),
                        S.MetricRow(
                            label="Median area difference",
                            value=100 * statistics.median(bias) if bias else None,
                            unit="%",
                        ),
                    ],
                )
            )

    model_meta = PROJECT_ROOT / "models" / "water_gbm.json"
    if model_meta.exists():
        meta = json.loads(model_meta.read_text(encoding="utf-8"))
        cv = meta["cv"]
        sections.append(
            S.ValidationSection(
                key="classifier",
                title="Water classifier, spatial cross-validation (training region)",
                summary=(
                    f"Gradient-boosted trees on {meta['pixels']:,} pixels from {meta['scenes']} scenes in Khumbu, Nepal, with Glacial Lake "
                    "Observatory labels; folds are 6 km blocks. Mixed shoreline pixels are excluded from training, so these numbers are an "
                    "upper bound: the independent tests above are the honest measure."
                ),
                rows=[
                    S.MetricRow(label="F1", value=cv["f1"]),
                    S.MetricRow(label="F1, Landsat", value=cv.get("f1_landsat")),
                    S.MetricRow(label="F1, Sentinel-2", value=cv.get("f1_sentinel2")),
                    S.MetricRow(label="Decision threshold", value=cv["threshold"]),
                ],
            )
        )

    replay_path = WEB_DATA_DIR / "replay.json"
    if replay_path.exists():
        replay = S.Replay.model_validate_json(replay_path.read_text(encoding="utf-8"))
        rows = [
            S.MetricRow(
                label="Pre-event rank",
                value=replay.pre_event_rank,
                detail=f"of {replay.lakes_ranked} lakes, data up to {replay.cutoff_date}",
            )
        ]
        for c in replay.comparisons:
            if c.simulated is not None:
                rows.append(S.MetricRow(label=f"{c.metric} (simulated)", value=c.simulated, unit=c.unit))
            if c.observed is not None and c.unit != "%":
                rows.append(S.MetricRow(label=f"{c.metric} (observed)", value=c.observed, unit=c.unit))
        sections.append(
            S.ValidationSection(
                key="replay",
                title=f"{replay.lake_name} replay ({replay.event_date})",
                summary="The pipeline rerun with data up to the cutoff, and its flood scenario compared with the scar mapped from Sentinel-2.",
                rows=rows,
            )
        )

    doc = S.Validation(generated_at=datetime.now(UTC), sections=sections)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "validation.json").write_text(doc.model_dump_json(indent=1), encoding="utf-8")
    print(f"{len(sections)} sections -> {REPORTS_DIR / 'validation.json'}")


if __name__ == "__main__":
    main()
