# Moraine: project plan

Moraine is a satellite screening system for Himalayan glacial lakes. It maps every lake
every year since 1988, tracks how each one grows, scores outburst hazard and downstream
exposure, simulates where a flood would go, and publishes an interactive watchlist.

The first region is **Sikkim (Teesta basin)**, home of South Lhonak lake, whose outburst on
4 October 2023 destroyed the Teesta-III dam at Chungthang. Everything is configured per
region, so the same pipeline scales to the rest of the Indian Himalaya.

> Moraine is a research screening tool. It ranks which lakes deserve attention; it does not
> predict when a lake will burst and it is not an official warning system.

---

## 1. Questions the project must answer

1. Where are the glacial lakes, and how big is each one in every year since 1988?
2. Which lakes are growing, and is the growth real or an artifact of changing sensors?
3. Which lakes are most likely to produce an outburst flood, and why?
4. If a lake burst, where would the water go, how fast, and what is in the way?
5. Using only data from before October 2023, would the system have ranked South Lhonak
   near the top, and would its simulated flood have reached Chungthang?

## 2. Data

| Need | Source | Access |
|---|---|---|
| Optical imagery 1988 to now | Landsat 4/5/7/8/9 Collection 2 Level-2 | Planetary Computer STAC (free) |
| Optical imagery 2016 to now | Sentinel-2 L2A | Planetary Computer STAC |
| Radar (stretch, monsoon months) | Sentinel-1 RTC | Planetary Computer STAC |
| Terrain | Copernicus DEM GLO-30 | Planetary Computer STAC |
| Ice and snow cover | ESA WorldCover 2021 (class 70) | Planetary Computer STAC |
| Buildings | Microsoft Global ML Building Footprints | Planetary Computer |
| Roads, bridges, settlements, hydropower | OpenStreetMap | Overpass API |
| Training labels (Nepal, 2017 to 2024) | Glacial Lake Observatory, Rawlins et al. 2026 | Zenodo 17802333, CC BY 4.0 |
| Independent reference (HMA, 2016/17 and 2022/24) | Kumar and Vijay 2025 inventory | Zenodo 17948783, CC BY 4.0 |
| Annual reference (HMA, 2008 to 2017) | Hi-MAG, Chen et al. 2020 | Zenodo 4275164, CC BY 4.0 |
| Historic outbursts | Global GLOF database v3.1, Lützow et al. 2023 | Zenodo 7924369, CC BY 4.0 |

Training labels (Nepal) and evaluation references (Sikkim, produced by other teams) come from
different places and different producers, so evaluation measures spatial transfer rather than
memorisation.

## 3. Pipeline

Each stage is a CLI command (`moraine <stage> --region sikkim`) that reads the previous
stage's outputs from the data directory and writes its own, together with a run manifest
(config hash, package versions, STAC item IDs used).

| # | Stage | Output |
|---|---|---|
| 0 | Region config (bbox, CRS, season window, thresholds) | `configs/regions/<region>.yaml` |
| 1 | Reference data download with checksums | `references/` |
| 2 | Scene search and selection (AOI cloud cover, sensor priority) | `scenes/<year>.json` |
| 3 | Terrain products: DEM, slope, aspect, flow direction | `terrain/*.tif` |
| 4 | Per-scene water probability with cloud, shadow and snow masks | `water/<sensor>/<scene>.tif` |
| 5 | Seasonal water occurrence per year, then lake polygons | `lakes/<year>.gpkg` |
| 6 | Lake identity across years, area series with uncertainty | `series/lakes.parquet` |
| 7 | Trend, change points, drainage events | `series/trends.parquet` |
| 8 | Hazard features and scores | `hazard/scores.parquet` |
| 9 | Flood scenario per lake: path, inundation, arrival times, exposure | `flood/<lake>.gpkg` |
| 10 | Risk tiers and watchlist | `risk/watchlist.parquet` |
| 11 | Replay: frozen pre-event run, observed flood scar, comparison | `replay/south_lhonak/` |
| 12 | Web export: typed JSON, GeoJSON, time-lapse frames | `web/public/data/` |

### Lake mapping (stages 4 to 5)
- **Seasonal window:** 1 September to 15 November. Lakes are ice-free and the monsoon clouds
  have cleared.
- **Per-scene classification, then aggregation:** each clear observation votes on whether a
  pixel is water. A pixel is lake if it is water in at least half of its valid observations.
  This copes with clouds and with the Landsat 7 scan-line gaps after 2003 without compositing.
- **Masks:** sensor cloud and shadow flags, terrain cast shadow computed from the DEM at each
  scene's sun angle, slope above 20 degrees, fill pixels.
- **Three classifiers, compared on the same references:**
  1. Rules baseline: NDWI and MNDWI thresholds with the masks above.
  2. Gradient-boosted pixel classifier on spectral bands, indices and terrain features,
     trained on Nepal labels.
  3. Small U-Net with spatial context (stretch, CPU-trainable on chips).
- **Sensor harmonisation:** Sentinel-2 reflectance offset after processing baseline 04.00,
  Landsat scale factors, and a cross-sensor area check on same-week Landsat and Sentinel-2
  pairs.

### Time series (stages 6 to 7)
- Stable lake IDs from the union of all yearly extents.
- Area uncertainty per observation: perimeter multiplied by half a pixel (standard in the
  glacial lake literature), plus a quality flag for the share of the lake buffer that was
  cloudy or shadowed.
- Theil-Sen slope with Mann-Kendall significance, piecewise change-point detection, and
  detection of sudden drainage (a large drop between consecutive years).

### Hazard (stage 8)
Two scorers, both reported:
1. **Transparent expert score** with documented weights: lake volume, growth rate and
   acceleration, glacier contact, steep slopes above the lake that could drop rock or ice into
   it, steepness of the outlet (dam proxy), and lakes upstream (cascades).
2. **Learned susceptibility** from historic outbursts in the GLOF database, with
   region-grouped cross-validation and rank-based metrics (recall at top k, PR-AUC), because
   positives are rare and reporting is biased toward North America.

### Flood scenario (stage 9)
- Outlet from the lake boundary and the D8 flow direction, with local pit breaching.
- Volume from an area-volume relation with uncertainty; peak discharge from published
  empirical relations, reported as a range.
- Downstream attenuation of the peak.
- Normal-depth hydraulics on DEM cross-sections every few hundred metres (Manning's equation)
  to estimate flow depth, inundation width and wave speed, giving arrival times.
- Exposure: buildings, settlements, roads, bridges and hydropower plants inside the inundation.

### Replay (stage 11)
- Rerun stages 2 to 10 with a data cutoff of 30 September 2023.
- Map the observed flood scar from Sentinel-2 images before and after 4 October 2023.
- Report South Lhonak's pre-event rank, the arrival time at Chungthang, and the agreement
  between the simulated inundation and the observed scar.

## 4. Web application

A static single-page app (Vite, React, TypeScript, Tailwind, MapLibre GL) that reads the
exported data, so it can be hosted for free on GitHub Pages.

**Explore (map)**
- 3D terrain with a Sentinel-2 cloudless basemap, hillshade and river overlay.
- Lakes coloured by risk tier. Hover for a tooltip, click to open the lake profile.
- Layer toggles: lakes, flood paths, ice cover, exposed assets. Legend and scale.

**Watchlist**
- Ranked table: sort by risk, growth, area or exposure; filter by tier, elevation, glacier
  contact and size; search by name or ID. Download as CSV or GeoJSON.

**Lake profile (deep-linkable `/lakes/:id`)**
- Key numbers: area now, change since the first observation, elevation, volume estimate.
- Area history chart with an uncertainty band, sensor markers, trend line and change points.
- Time-lapse player with play, scrub and a before/after swipe between any two years.
- Hazard breakdown showing how much each factor contributed and the regional percentile.
- Flood scenario: path and inundation on the map, peak discharge range, and an arrival-time
  table for settlements, bridges and hydropower plants.
- Provenance and quality: scenes used per year, masked share, model confidence.

**South Lhonak replay**
- A scrolling case study: the lake before the event, the frozen pre-event ranking, the
  simulated flood next to the observed scar, and what the system got right and wrong.

**What changed**
- Lakes with notable change in the latest season: new lakes, fast growth, drainage events.

**Methods and data**
- Validation metrics read from the experiment reports, limitations, sources and licences.

**Quality bar**
- Light and dark themes, responsive down to phone width (bottom sheet instead of side panel),
  keyboard navigation and visible focus, URL state for every view, skeleton loading states,
  error boundaries, lazy loading of per-lake data.

## 5. Engineering practices

- `src/` layout, typed code (mypy), ruff lint and format, pre-commit hooks.
- Unit tests on synthetic rasters with no network access. Tests that hit real services are
  marked `network` and run separately.
- Region and model settings in YAML, validated with pydantic.
- Large data lives outside the OneDrive-synced project folder
  (`%LOCALAPPDATA%\moraine` by default, `MORAINE_DATA_DIR` to override).
- The web data contract is defined once as pydantic models. Their JSON Schema generates the
  TypeScript types, so the pipeline and the app cannot drift apart.
- GitHub Actions CI: Python lint, type check and tests; web lint, type check, tests and build.
- Every number in the README is produced by a script in `experiments/` and stored in
  `experiments/reports/`.

## 6. Status and changes from the original plan

| Milestone | Status | Notes |
|---|---|---|
| M0 Scaffold | done | CLI (`moraine --help`), configs, CI, pre-commit, mypy/ruff clean |
| M1 Data | done | Greedy scene selection (a single Landsat pass covers only part of the region, so passes are combined until each pixel has enough clear looks) |
| M2 Lake mapping | done | Learned classifier beats the threshold baseline on the independent 2016–17 inventory (pixel F1 0.87 vs 0.77) |
| M3 Time series | done | Lake-year quality judged from the shoreline ring; persistence filter drops one-off detections |
| M4 Hazard | done (expert score) | The learned susceptibility model from the GLOF database is deferred (see below) |
| M5 Flood | done | Muskingum–Cunge routing; flood scenarios run in parallel |
| M6 Replay | done | |
| M7 Web app | done | |
| M8 Monitoring | changed | A scheduled CI job cannot hold the imagery cache; updates run locally (`moraine pipeline`) and the deploy workflow publishes the result |

Findings that changed the design along the way:

- **Sensor cloud masks reject glacial lakes.** Landsat's CFMask flagged 60–98% of South Lhonak
  as cloud or "dilated cloud" in most scenes, because bright silt-laden water looks like cloud.
  Moraine ignores the dilation buffer and overrules cloud and snow flags where the pixel is
  spectrally water (dark in near- and shortwave-infrared, positive NDWI).
- **Glaciers are not clouds.** Screening counted snow and ice as "not clear", which made every
  year look cloudy; snow is now treated as seen for screening and as unknown for lake votes.
- **One clear look per year.** Before 2013 many seasons have only one clear look per pixel, so a
  single look may decide a pixel; each lake-year records its look count and observed share.
- **Dark water is flagged as cloud shadow.** Even after the cloud fix, 30–70% of South Lhonak
  was "cloud shadow" in clear Landsat scenes. Cloud-shadow flags are now overruled too, but only
  for clearly open water (NDWI above 0.3), so shadowed snow cannot pass.
- **Glacier-contact lakes looked unobserved.** A lake-year's quality comes from how much of its
  shoreline was seen; where the shore is a glacier, the ice is masked as snow in every look.
  Glacier ice on the shoreline (outside the lake's usual extent) now counts as seen.
- **Calibration without peeking.** Glacier contact now means large ice bodies (≥ 0.5 km²) within
  500 m, and a flood only counts as damaging while its peak stays above 300 m³/s (plus a 3 km
  local zone). Both changes came from the region-wide score distributions, not from South
  Lhonak's rank.
- **The "60 ha" myth.** South Lhonak's post-event area was widely reported as 60 ha, from radar
  images that researchers later called misleading; Planet imagery gives 170 → 150 ha, and Moraine
  independently measures 1.70 → 1.53 km². Most of the water left by the level dropping, which an
  area-based volume estimate cannot see, so the replay uses only the blind flood scenario.

Deferred (stretch): learned GLOF susceptibility from the global database (Lützow et al. 2023);
Sentinel-1 radar for monsoon months; a U-Net; more regions.

## 7. Milestones

| Milestone | Scope | Done when |
|---|---|---|
| M0 Scaffold | Package, CLI, config, CI, docs | `moraine --help` works; CI green |
| M1 Data | References, scene selection, terrain, imagery reads | Sikkim scenes and DEM cached |
| M2 Lake mapping | Masks, rules baseline, learned classifier, vectorising | F1 and area error reported against Kumar and Vijay |
| M3 Time series | IDs, areas, uncertainty, trends, change points | South Lhonak 1988 to 2025 curve matches published growth |
| M4 Hazard | Features, expert score, learned model | Ranked watchlist and cross-validated metrics |
| M5 Flood | Routing, hydraulics, exposure | Paths and arrival times for top lakes |
| M6 Replay | Cutoff run, observed scar, comparison | Replay report |
| M7 Web app | All views above | Deployed static build |
| M8 Monitoring | Monthly update job, change feed | Scheduled workflow runs |
| Stretch | U-Net, Sentinel-1 for the monsoon, more regions | |
