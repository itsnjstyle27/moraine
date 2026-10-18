"""Command-line entry point: ``moraine <stage> --region sikkim``."""

from __future__ import annotations

from datetime import date
from typing import Annotated

import typer

from moraine.config import RegionConfig, load_region
from moraine.log import setup_logging

app = typer.Typer(
    add_completion=False, no_args_is_help=True, help="Satellite screening of Himalayan glacial lakes."
)

RegionOpt = Annotated[
    str, typer.Option("--region", "-r", help="Region name in configs/regions or a YAML path")
]
YearsOpt = Annotated[str | None, typer.Option("--years", help="Year or range, e.g. 2023 or 1990-2000")]
ForceOpt = Annotated[bool, typer.Option("--force", help="Recompute even if outputs exist")]


def _years(region: RegionConfig, spec: str | None) -> list[int]:
    if not spec:
        return region.years
    if "-" in spec:
        start, end = (int(p) for p in spec.split("-", 1))
        return list(range(start, end + 1))
    return [int(y) for y in spec.split(",")]


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    setup_logging("DEBUG" if verbose else "INFO")


@app.command()
def references(
    keys: Annotated[list[str] | None, typer.Argument(help="Datasets to fetch (default: all)")] = None,
) -> None:
    """Download and verify the published reference datasets."""
    from moraine.references import REFERENCES, fetch

    for key in keys or list(REFERENCES):
        typer.echo(f"{key}: {fetch(key)}")


@app.command()
def scenes(
    region: RegionOpt = "sikkim",
    years: YearsOpt = None,
    sensor: Annotated[list[str] | None, typer.Option("--sensor", help="landsat and/or sentinel2")] = None,
    force: ForceOpt = False,
) -> None:
    """Search, screen and select post-monsoon acquisitions for each year."""
    from moraine.pipeline import scenes as stage

    cfg = load_region(region)
    stage.run(cfg, _years(cfg, years), sensor, force=force)


@app.command()
def water(
    region: RegionOpt = "sikkim",
    years: YearsOpt = None,
    method: Annotated[str, typer.Option(help="rules or gbm")] = "gbm",
    force: ForceOpt = False,
) -> None:
    """Classify water in every selected acquisition and aggregate yearly water occurrence."""
    from moraine.pipeline import water as stage

    cfg = load_region(region)
    stage.run(cfg, _years(cfg, years), method=method, force=force)


@app.command()
def composites(region: RegionOpt = "sikkim", years: YearsOpt = None) -> None:
    """Rebuild the yearly true-colour composites (time-lapse source) from cached imagery."""
    from moraine.pipeline import water as stage

    cfg = load_region(region)
    stage.composites(cfg, _years(cfg, years))


@app.command()
def lakes(region: RegionOpt = "sikkim", years: YearsOpt = None, method: str = "gbm") -> None:
    """Vectorise yearly lake outlines and assign stable lake IDs."""
    from moraine.pipeline import lakes as stage

    cfg = load_region(region)
    stage.run(cfg, _years(cfg, years), method=method)


MethodOpt = Annotated[str, typer.Option("--method", "-m", help="Water classifier: rules or gbm")]
TagOpt = Annotated[str, typer.Option("--tag", help="Output variant, e.g. a replay cutoff")]


@app.command()
def series(region: RegionOpt = "sikkim", method: MethodOpt = "gbm", tag: TagOpt = "") -> None:
    """Per-lake area series with uncertainty and quality; trends, change points, drainage."""
    from moraine.pipeline import series as stage

    stage.run(load_region(region), method=method, tag=tag)


@app.command()
def exposure(region: RegionOpt = "sikkim", force: ForceOpt = False) -> None:
    """Download building footprints, OpenStreetMap assets and lake names for the flood area."""
    from moraine import exposure as exp

    cfg = load_region(region)
    typer.echo(f"buildings: {len(exp.buildings(cfg, force=force))}")
    typer.echo(f"OSM: {exp.osm_features(cfg, force=force).kind.value_counts().to_dict()}")
    typer.echo(f"named lakes: {len(exp.lake_names(cfg, force=force))}")


@app.command()
def assess(region: RegionOpt = "sikkim", method: MethodOpt = "gbm", tag: TagOpt = "") -> None:
    """Hazard factors, flood scenarios, exposure, risk tiers and ranks."""
    from moraine.pipeline import assess as stage

    risk = stage.run(load_region(region), method=method, tag=tag)
    typer.echo(risk[["name", "tier", "hazard", "exposure", "risk", "area_km2"]].head(15).to_string())


@app.command()
def export(
    region: RegionOpt = "sikkim",
    method: MethodOpt = "gbm",
    frames: Annotated[int, typer.Option(help="Lakes (by rank) that get time-lapse frames")] = 60,
) -> None:
    """Write the web app's data (manifest, lakes, details, floods, frames, changes, replay)."""
    from moraine.export.web import run as export_run

    export_run(load_region(region), method=method, frames_top=frames)


@app.command()
def pipeline(
    region: RegionOpt = "sikkim",
    method: MethodOpt = "gbm",
    skip_replay: Annotated[bool, typer.Option("--skip-replay")] = False,
) -> None:
    """Run every stage in order: scenes, water, lakes, series, exposure, assess, replay, export.

    Each stage reuses cached outputs, so a rerun only does what changed.
    """
    from moraine import exposure as exp
    from moraine.export.web import run as export_run
    from moraine.pipeline import assess as assess_stage
    from moraine.pipeline import lakes as lakes_stage
    from moraine.pipeline import scenes as scenes_stage
    from moraine.pipeline import series as series_stage
    from moraine.pipeline import water as water_stage
    from moraine.pipeline.replay import run as replay_run

    cfg = load_region(region)
    scenes_stage.run(cfg)
    water_stage.run(cfg, cfg.years, method=method)
    lakes_stage.run(cfg, cfg.years, method=method)
    series_stage.run(cfg, method=method)
    exp.buildings(cfg)
    exp.osm_features(cfg)
    exp.lake_names(cfg)
    assess_stage.run(cfg, method=method)
    if cfg.replay and not skip_replay:
        replay_run(cfg, method=method)
    export_run(cfg, method=method)


@app.command()
def replay(region: RegionOpt = "sikkim", method: MethodOpt = "gbm") -> None:
    """The South Lhonak replay: blind pre-event ranking, observed scar, simulated vs observed."""
    from moraine.pipeline.replay import run as replay_run

    result = replay_run(load_region(region), method=method)
    for line in result.findings:
        typer.echo(f"- {line}")


@app.command("train-water")
def train_water(
    region: RegionOpt = "khumbu",
    years: YearsOpt = "2018,2020,2022,2024",
) -> None:
    """Train the gradient-boosted water classifier on Glacial Lake Observatory labels."""
    from moraine.mapping.train import train
    from moraine.pipeline.water import MODELS_DIR

    cfg = load_region(region)
    meta = train(cfg, _years(cfg, years), MODELS_DIR / "water_gbm.txt")
    typer.echo(f"Spatial CV: {meta['cv']}")


@app.command()
def schema() -> None:
    """Write the JSON Schema of the web data contract to web/public/data/schema.json."""
    from moraine.export.contract import write_schema
    from moraine.paths import WEB_DATA_DIR

    typer.echo(write_schema(WEB_DATA_DIR / "schema.json"))


@app.command()
def info(region: RegionOpt = "sikkim") -> None:
    """Show the resolved region configuration and data locations."""
    cfg = load_region(region)
    grid = cfg.mapping_grid(30.0)
    typer.echo(f"{cfg.title}  ({cfg.name}, config {cfg.config_hash()})")
    typer.echo(f"  data:     {cfg.paths.root}")
    typer.echo(f"  CRS:      {cfg.crs}")
    typer.echo(f"  mapping:  {cfg.mapping_bbox}  -> {grid.width} x {grid.height} px at 30 m")
    typer.echo(f"  years:    {cfg.first_year}-{cfg.last_year}, season {cfg.season.start} to {cfg.season.end}")
    if cfg.replay:
        typer.echo(
            f"  replay:   {cfg.replay.lake_name}, event {cfg.replay.event_date}, cutoff {cfg.replay.cutoff_date}"
        )


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


if __name__ == "__main__":
    app()
