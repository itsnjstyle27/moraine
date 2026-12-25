import re

import pytest
from shapely.geometry import Polygon, box

from moraine.export.contract import json_schema
from moraine.export.frames import display_outline, frame_box, svg_path
from moraine.export.web import eta_label
from moraine.pipeline.assess import exposure_index, tier


def staircase_lake() -> Polygon:
    # A 300 m x 150 m lake drawn with 30 m pixel steps on one side.
    cells = [
        box(x, y, x + 30, y + 30)
        for x in range(0, 300, 30)
        for y in range(0, 150, 30)
        if not (x > 210 and y > 90)
    ]
    from shapely.ops import unary_union

    return unary_union(cells)


def test_display_outline_smooths_but_keeps_area() -> None:
    lake = staircase_lake()
    smooth = display_outline(lake)
    assert smooth.is_valid
    assert smooth.area == pytest.approx(lake.area, rel=0.08)
    assert len(smooth.exterior.coords) >= 4


def test_display_outline_leaves_tiny_lakes_alone() -> None:
    tiny = box(0, 0, 30, 30)
    assert display_outline(tiny).area == pytest.approx(tiny.area, rel=0.01)


def test_svg_path_stays_inside_viewbox() -> None:
    lake = staircase_lake()
    frame = frame_box(lake)
    width, height = frame.viewbox
    path = svg_path(lake, frame)
    assert path.startswith("M") and path.endswith("Z")
    numbers = [float(v) for v in re.findall(r"-?\d+\.?\d*", path)]
    xs, ys = numbers[0::2], numbers[1::2]
    assert min(xs) >= 0 and max(xs) <= width
    assert min(ys) >= 0 and max(ys) <= height


def test_exposure_index_bounded_and_monotone() -> None:
    assert exposure_index(0, 0, 0, 0.0) == 0.0
    low = exposure_index(10, 0, 1, 1.0)
    high = exposure_index(2000, 3, 10, 20.0)
    assert 0 < low < high <= 1.0
    assert exposure_index(10**6, 10, 100, 1000.0) == 1.0


@pytest.mark.parametrize(
    ("hazard", "exposure", "years", "expected"),
    [
        (0.6, 0.6, 10, "very_high"),
        (0.6, 0.3, 10, "high"),
        (0.4, 0.6, 10, "high"),
        (0.4, 0.3, 10, "moderate"),
        (0.6, 0.0, 10, "moderate"),
        (0.1, 0.1, 10, "low"),
        (0.9, 0.9, 2, "insufficient_data"),
    ],
)
def test_risk_matrix(hazard: float, exposure: float, years: int, expected: str) -> None:
    assert tier(hazard, exposure, years) == expected


def test_contract_schema_is_generator_friendly() -> None:
    schema = json_schema()
    assert set(schema["properties"]) >= {"Manifest", "LakeDetail", "Replay"}
    flood = schema["$defs"]["FloodScenario"]["properties"]["volume_mcm"]
    assert "prefixItems" not in flood and len(flood["items"]) == 3
    assert "title" not in schema["$defs"]["LakeSummary"]["properties"]["id"]


def test_eta_label_carries_rounded_minutes_into_hours() -> None:
    assert [eta_label(m) for m in (45.2, 59.7, 119.7, 125)] == [
        "45 min",
        "1 h 00 min",
        "2 h 00 min",
        "2 h 05 min",
    ]
