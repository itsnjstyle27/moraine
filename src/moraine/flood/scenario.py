"""One lake's outburst scenario: volume -> peak discharge -> path -> routed wave -> inundation
-> exposed assets with arrival times."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import rasterio.features
from scipy import ndimage
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from moraine.flood import empirical, hydraulics, path, routing
from moraine.grid import Grid

STATION_SPACING_M = 250.0
SECTION_HALF_WIDTH_M = 1500.0
SECTION_STEP_M = 15.0
SLOPE_WINDOW_M = 1000.0
DT_S = 10.0
HORIZON_S = 18 * 3600.0
# The flood counts as damaging while its peak stays above a fifth of the breach peak and above an
# absolute floor (a large monsoon flood on a Sikkim tributary); small lakes keep a short local zone
# below the outlet for debris flows.
REACH_FRACTION = 0.2
DAMAGING_DISCHARGE_M3S = 300.0
MIN_REACH_M = 3000.0
SETTLEMENT_BUFFER_M = 300.0
ASSET_BUFFER_M = 150.0
MAJOR_ROADS = ("trunk", "primary", "secondary", "tertiary")


@dataclass
class Station:
    chainage_m: float
    x: float
    y: float
    bed_m: float
    slope: float
    peak_m3s: float = 0.0
    front_s: float | None = None
    peak_time_s: float | None = None
    depth_m: float = 0.0
    width_m: float = 0.0
    velocity_ms: float = 0.0


@dataclass
class Arrival:
    name: str
    kind: str
    chainage_m: float
    arrival_s: float
    peak_m3s: float
    depth_m: float
    x: float
    y: float


@dataclass
class FloodScenario:
    volume_m3: tuple[float, float, float]
    released_m3: float
    peak: empirical.PeakDischarge
    stations: list[Station]
    path_line: LineString
    inundation: BaseGeometry
    reach_m: float
    arrivals: list[Arrival] = field(default_factory=list)
    buildings: int = 0
    roads_m: float = 0.0
    bridges: int = 0
    hydropower: int = 0


def _lake_outlet(lake: BaseGeometry, dem: np.ndarray, grid: Grid) -> tuple[int, int]:
    mask = rasterio.features.rasterize(
        [(lake, 1)], out_shape=grid.shape, transform=grid.transform, fill=0, dtype="uint8"
    ).astype(bool)
    if not mask.any():
        r, c = grid.xy_to_rowcol(*lake.representative_point().coords[0])
        mask[r, c] = True
    return path.outlet(dem, mask)


def _fractional_rowcol(grid: Grid) -> Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
    """Projected coordinates -> fractional (row, col) of pixel centres, for interpolation."""
    inv = ~grid.transform

    def convert(xs: np.ndarray, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        cols = inv.a * xs + inv.b * ys + inv.c
        rows = inv.d * xs + inv.e * ys + inv.f
        return np.asarray(rows) - 0.5, np.asarray(cols) - 0.5

    return convert


def simulate(
    lake: BaseGeometry,
    area_m2: float,
    dem: np.ndarray,
    grid: Grid,
    *,
    release_fraction: float = empirical.RELEASE_FRACTION[1],
    discharge: str = "central",
    max_length_m: float = 250_000.0,
) -> FloodScenario:
    """Simulate an outburst of ``lake`` (a polygon in the grid CRS) over ``dem``."""
    volume = empirical.volume_range_m3(area_m2)
    released = volume[1] * release_fraction
    peak = empirical.peak_discharge(released, empirical.mean_depth_m(area_m2))
    q_peak = {"low": peak.low, "central": peak.central, "high": peak.high}[discharge]

    # Path: D8 cells -> projected coordinates -> smoothed -> regular stations.
    start = _lake_outlet(lake, dem, grid)
    cells = path.trace(dem, start, grid.resolution, max_length_m)
    xy = np.array([grid.rowcol_to_xy(r, c) for r, c in cells])
    if len(xy) < 3:
        raise ValueError("flow path too short")
    pts, chain = path.resample(path.smooth_polyline(xy, 7), STATION_SPACING_M)
    to_rc = _fractional_rowcol(grid)
    rows, cols = to_rc(pts[:, 0], pts[:, 1])
    filled = dem if not np.isnan(dem).any() else np.nan_to_num(dem, nan=float(np.nanmax(dem)))
    bed = ndimage.map_coordinates(filled, [rows, cols], order=1, mode="nearest")
    # Beds along a D8 path are noisy; a running minimum from upstream keeps them monotone.
    bed = np.minimum.accumulate(bed)
    k = max(1, int(SLOPE_WINDOW_M / STATION_SPACING_M))
    slopes = np.array(
        [
            (bed[max(0, i - k)] - bed[min(len(bed) - 1, i + k)])
            / ((min(len(bed) - 1, i + k) - max(0, i - k)) * STATION_SPACING_M)
            for i in range(len(bed))
        ]
    )
    stations = [
        Station(float(chain[i]), float(pts[i, 0]), float(pts[i, 1]), float(bed[i]), float(slopes[i]))
        for i in range(len(pts))
    ]

    # Sections and routing, reach by reach.
    sections = []
    for i, st in enumerate(stations):
        j0, j1 = max(0, i - 2), min(len(stations) - 1, i + 2)
        direction = (stations[j1].x - stations[j0].x, stations[j1].y - stations[j0].y)
        sections.append(
            hydraulics.sample_section(
                filled, to_rc, (st.x, st.y), direction, SECTION_HALF_WIDTH_M, SECTION_STEP_M, st.slope
            )
        )

    hydrograph = routing.triangular_hydrograph(released, q_peak, DT_S)
    n_steps = int(HORIZON_S / DT_S)
    q = np.zeros(n_steps)
    q[: min(n_steps, len(hydrograph))] = hydrograph[:n_steps]
    left_pts, right_pts = [], []
    for i, st in enumerate(stations):
        if i > 0:
            ref = hydraulics.normal_flow(sections[i - 1], (2 / 3) * float(np.max(q)))
            reach = routing.ReachHydraulics(
                length=STATION_SPACING_M,
                celerity=5 / 3 * ref.velocity,
                top_width=ref.top_width,
                slope=sections[i - 1].slope,
                reference_discharge=(2 / 3) * float(np.max(q)),
            )
            q = routing.route_reach(q, reach, DT_S)
        st.peak_m3s = float(np.max(q))
        st.front_s = routing.front_arrival(q, DT_S)
        st.peak_time_s = float(np.argmax(q) * DT_S)
        flow = hydraulics.normal_flow(sections[i], st.peak_m3s)
        st.depth_m, st.width_m, st.velocity_ms = flow.depth, flow.top_width, flow.velocity
        # Water edges in map coordinates.
        dx, dy = (
            (stations[min(i + 1, len(stations) - 1)].x - stations[max(i - 1, 0)].x),
            (stations[min(i + 1, len(stations) - 1)].y - stations[max(i - 1, 0)].y),
        )
        norm = np.hypot(dx, dy) or 1.0
        px, py = -dy / norm, dx / norm
        left_pts.append((st.x + flow.left * px, st.y + flow.left * py))
        right_pts.append((st.x + flow.right * px, st.y + flow.right * py))

    inundation = _ribbon(left_pts, right_pts)
    breach_peak = stations[0].peak_m3s
    threshold = max(REACH_FRACTION * breach_peak, DAMAGING_DISCHARGE_M3S)
    damaging = [i for i, s in enumerate(stations) if s.peak_m3s >= threshold]
    local = [i for i, s in enumerate(stations) if s.chainage_m <= MIN_REACH_M]
    reach_idx = max(damaging + local, default=0)
    return FloodScenario(
        volume_m3=volume,
        released_m3=released,
        peak=peak,
        stations=stations,
        path_line=LineString(pts),
        inundation=inundation,
        reach_m=stations[reach_idx].chainage_m,
    )


def _ribbon(
    left: list[tuple[float, float]], right: list[tuple[float, float]], chunk: int = 12
) -> BaseGeometry:
    """Inundation polygon from the left and right water edges, built in short overlapping
    chunks so bends do not produce self-intersecting rings."""
    parts = []
    for start in range(0, len(left) - 1, chunk):
        end = min(len(left), start + chunk + 1)
        ring = left[start:end] + right[start:end][::-1]
        if len(ring) >= 4:
            poly = Polygon(ring).buffer(0)
            if not poly.is_empty:
                parts.append(poly)
    merged = unary_union(parts) if parts else Polygon()
    return merged.simplify(10.0)


def assess_exposure(
    scenario: FloodScenario,
    buildings: gpd.GeoDataFrame,
    osm: gpd.GeoDataFrame,
    pois: Sequence[tuple[str, str, float, float]] | None = None,
) -> FloodScenario:
    """Count buildings, roads, bridges and hydropower in the inundation (up to the reach) and
    list named places along the path with their simulated arrival times."""
    stations = scenario.stations
    reach_line = LineString(
        [(s.x, s.y) for s in stations if s.chainage_m <= scenario.reach_m]
        or [(stations[0].x, stations[0].y)] * 2
    )
    zone = scenario.inundation.intersection(reach_line.buffer(SECTION_HALF_WIDTH_M + 50))
    if zone.is_empty:
        return scenario

    scenario.buildings = int(buildings.sindex.query(zone, predicate="contains").size) if len(buildings) else 0
    roads = osm[osm.kind == "road"]
    scenario.roads_m = float(roads.geometry.intersection(zone).length.sum()) if len(roads) else 0.0
    bridges = osm[(osm.kind == "bridge") & osm.intersects(zone.buffer(ASSET_BUFFER_M))]
    scenario.bridges = len(bridges)
    hydro = osm[osm.kind.isin(["hydropower", "dam"]) & osm.intersects(zone.buffer(ASSET_BUFFER_M))]
    scenario.hydropower = len(hydro)

    station_xy = np.array([(s.x, s.y) for s in stations])

    def nearest_station(geom: BaseGeometry) -> Station:
        pt = geom.centroid if not isinstance(geom, Point) else geom
        d = np.hypot(station_xy[:, 0] - pt.x, station_xy[:, 1] - pt.y)
        return stations[int(np.argmin(d))]

    arrivals: list[Arrival] = []
    seen: set[str] = set()

    def add(name: object, kind: str, geom: BaseGeometry) -> None:
        if not isinstance(name, str) or not name.strip() or name in seen:
            return
        st = nearest_station(geom)
        if st.front_s is None or st.chainage_m > scenario.reach_m:
            return
        seen.add(name)
        pt = geom.centroid if not isinstance(geom, Point) else geom
        arrivals.append(Arrival(name, kind, st.chainage_m, st.front_s, st.peak_m3s, st.depth_m, pt.x, pt.y))

    for _, row in hydro.iterrows():
        add(row["name"], "hydropower" if row.kind == "hydropower" else "dam", row.geometry)
    places = osm[osm.kind.isin(["town", "village"]) & osm.intersects(zone.buffer(SETTLEMENT_BUFFER_M))]
    for _, row in places.iterrows():
        add(row["name"], "town" if row.kind == "town" else "village", row.geometry)
    # Bridges carrying main roads only (footbridges are numerous and rarely named usefully).
    named_bridges = bridges[bridges["name"].notna() & bridges["highway"].isin(MAJOR_ROADS)]
    for _, row in named_bridges.iterrows():
        add(row["name"], "bridge", row.geometry)
    for name, kind, x, y in pois or []:
        if Point(x, y).distance(zone) <= SETTLEMENT_BUFFER_M:
            add(name, kind, Point(x, y))
    scenario.arrivals = sorted(arrivals, key=lambda a: a.chainage_m)
    return scenario


def as_multipolygon(geom: BaseGeometry) -> MultiPolygon:
    if isinstance(geom, MultiPolygon):
        return geom
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    return MultiPolygon(polys)
