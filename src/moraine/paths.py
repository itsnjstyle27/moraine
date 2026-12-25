"""Where Moraine keeps its data.

Imagery caches reach several gigabytes, so they live outside the (often cloud-synced) project
folder: ``%LOCALAPPDATA%\\moraine`` on Windows, ``~/.local/share/moraine`` on Linux. Set
``MORAINE_DATA_DIR`` to put them somewhere else.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from platformdirs import user_data_dir

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "configs"
WEB_DATA_DIR = PROJECT_ROOT / "web" / "public" / "data"
REPORTS_DIR = PROJECT_ROOT / "experiments" / "reports"


def data_root() -> Path:
    override = os.environ.get("MORAINE_DATA_DIR")
    root = Path(override) if override else Path(user_data_dir("moraine", appauthor=False))
    root.mkdir(parents=True, exist_ok=True)
    return root


@dataclass(frozen=True)
class RegionPaths:
    """Directory layout for one region's pipeline outputs."""

    region: str
    root: Path

    @classmethod
    def for_region(cls, region: str) -> RegionPaths:
        return cls(region=region, root=data_root() / "regions" / region)

    def _dir(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @cached_property
    def scenes(self) -> Path:
        return self._dir("scenes")

    @cached_property
    def terrain(self) -> Path:
        return self._dir("terrain")

    @cached_property
    def water(self) -> Path:
        return self._dir("water")

    @cached_property
    def lakes(self) -> Path:
        return self._dir("lakes")

    @cached_property
    def series(self) -> Path:
        return self._dir("series")

    @cached_property
    def hazard(self) -> Path:
        return self._dir("hazard")

    @cached_property
    def flood(self) -> Path:
        return self._dir("flood")

    @cached_property
    def exposure(self) -> Path:
        return self._dir("exposure")

    @cached_property
    def replay(self) -> Path:
        return self._dir("replay")

    @cached_property
    def thumbs(self) -> Path:
        return self._dir("thumbs")


def variant(method: str, tag: str = "") -> str:
    """Output directory name of a classifier method, plus a variant such as the replay cutoff."""
    return f"{method}@{tag}" if tag else method


def references_dir() -> Path:
    path = data_root() / "references"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir(kind: str) -> Path:
    path = data_root() / "cache" / kind
    path.mkdir(parents=True, exist_ok=True)
    return path
