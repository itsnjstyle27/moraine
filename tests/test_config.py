from datetime import date

import pytest
from pydantic import ValidationError

from moraine.config import RegionConfig, ReplaySettings, Season, load_region


def test_sikkim_config_loads() -> None:
    cfg = load_region("sikkim")
    assert cfg.crs == "EPSG:32645"
    assert cfg.replay is not None and cfg.replay.event_date == date(2023, 10, 4)
    assert cfg.years[0] == cfg.first_year


def test_season_interval() -> None:
    assert Season(start="09-01", end="11-15").interval(2020) == "2020-09-01/2020-11-15"


def test_bad_season_rejected() -> None:
    with pytest.raises(ValidationError):
        Season(start="13-01")


def test_cutoff_must_precede_event() -> None:
    with pytest.raises(ValidationError):
        ReplaySettings(
            lake_name="x", lake_lon=0, lake_lat=0, event_date=date(2023, 1, 1), cutoff_date=date(2023, 2, 1)
        )


def test_invalid_bbox_rejected() -> None:
    with pytest.raises(ValidationError):
        RegionConfig(
            name="x", title="x", crs="EPSG:32645", mapping_bbox=(1, 1, 0, 2), flood_bbox=(0, 0, 1, 1)
        )


def test_config_hash_is_stable() -> None:
    assert load_region("sikkim").config_hash() == load_region("sikkim").config_hash()
