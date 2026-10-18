"""Write the results block of README.md from the experiment reports and the exported data.

Everything between <!-- RESULTS:START --> and <!-- RESULTS:END --> is generated, so the numbers
in the README always match experiments/reports and web/public/data.

    python experiments/update_readme.py
"""

from __future__ import annotations

import json
import re

from moraine.export import schema as S
from moraine.paths import PROJECT_ROOT, REPORTS_DIR, WEB_DATA_DIR

START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"


def mapping_table() -> list[str]:
    path = REPORTS_DIR / "mapping.json"
    if not path.exists():
        return []
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    rows = [
        "**Lake mapping against independent inventories** (`experiments/evaluate_mapping.py`; the classifier",
        "was trained on Nepal and never saw these lakes):",
        "",
        "| Reference | Classifier | Pixel F1 | IoU | Lakes detected | ≥ 0.05 km² detected | Median area difference |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r["reference"].startswith("Hi-MAG"):
            continue
        lk = r["lakes"]
        big = [v for k, v in lk["detection_by_size"].items() if not k.startswith("0.009")]
        big_rate = sum(v["detected"] for v in big) / max(1, sum(v["reference_lakes"] for v in big))
        bias = lk.get("area", {}).get("median_rel_error")
        rows.append(
            f"| {r['reference']} | {'learned (GBM)' if r['method'] == 'gbm' else 'threshold baseline'} | "
            f"{r['pixel']['f1']:.2f} | {r['pixel']['iou']:.2f} | {100 * lk['detection_rate']:.0f}% | {100 * big_rate:.0f}% | "
            f"{'–' if bias is None else f'{100 * bias:+.0f}%'} |"
        )
    himag = [r for r in results if r["reference"].startswith("Hi-MAG")]
    if himag:
        f1 = sorted(r["pixel"]["f1"] for r in himag)
        rows += [
            "",
            f"Year by year against Hi-MAG (2008–2017, {len(himag)} years): median pixel F1 {f1[len(f1) // 2]:.2f} (range {f1[0]:.2f}–{f1[-1]:.2f}).",
        ]
    return rows


def replay_block() -> list[str]:
    path = WEB_DATA_DIR / "replay.json"
    if not path.exists():
        return []
    replay = S.Replay.model_validate_json(path.read_text(encoding="utf-8"))
    rows = ["", f"**South Lhonak replay** (`moraine replay`, data up to {replay.cutoff_date}):", ""]
    rows += [f"- {finding}" for finding in replay.findings]
    return rows


def headline() -> list[str]:
    path = WEB_DATA_DIR / "manifest.json"
    if not path.exists():
        return []
    m = S.Manifest.model_validate_json(path.read_text(encoding="utf-8"))
    s = m.stats
    tiers = {t.tier: t.lakes for t in m.tiers}
    change = (
        ""
        if s.epoch_change_pct is None
        else f" Total lake area changed by {s.epoch_change_pct:+.0f}% between {s.early_epoch[0]}–{s.early_epoch[1]} and {s.recent_epoch[0]}–{s.recent_epoch[1]} (lakes observed in both)."
    )
    return [
        f"**{m.region.title}:** {s.lakes} glacial lakes mapped from {s.acquisitions} satellite acquisitions over {s.years_observed} autumns. "
        f"{s.lakes_growing} are growing significantly, {s.new_lakes} formed since the early epoch.{change} "
        f"Risk tiers: {tiers.get('very_high', 0)} very high, {tiers.get('high', 0)} high, {tiers.get('moderate', 0)} moderate.",
        "",
    ]


def main() -> None:
    readme = PROJECT_ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    block = "\n".join([START, "## Results", "", *headline(), *mapping_table(), *replay_block(), END])
    new = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda _: block, text, flags=re.DOTALL)
    readme.write_text(new, encoding="utf-8")
    print("README results updated")


if __name__ == "__main__":
    main()
