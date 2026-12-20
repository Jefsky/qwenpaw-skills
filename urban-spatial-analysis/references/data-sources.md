# Data sources, checks and write-up

## The three tables

| File | Columns | Notes |
| --- | --- | --- |
| facilities | `id,name,lat,lon,category` | One row per existing facility. `category` defaults to `facility` when blank; keep it short and stable (`clinic`, `school`, `park`, `bus_stop`) |
| demand | `id,name,lat,lon,weight` | One row per demand point: neighbourhood centroid, block, grid cell or building cluster. `weight` defaults to 1 (plain counts). Use residents, households, pupils or whatever the analysis question means by demand, and say which |
| candidates | `id,name,lat,lon` | Optional. Sites to shortlist for a new facility |

All coordinates are WGS84 decimal degrees, latitude in `-90..90` and longitude in `-180..180`. CSV columns are `lat,lon`; GeoJSON and most web maps use `[lon, lat]` order. UTM or other projected coordinates must be converted first (for example in QGIS or with pyproj); the script assumes degrees.

## Facilities from OpenStreetMap

Use the Overpass API (POST a query to `https://overpass-api.de/api/interpreter`, or a mirror such as `https://overpass.kumi.systems/api/interpreter`) or a public GIS MCP server that wraps it. Query nodes and ways inside a bounding box and ask for way centres:

```
[out:json][timeout:60];
(
  node["amenity"~"^(clinic|doctors)$"](31.15,121.35,31.30,121.60);
  way["amenity"~"^(clinic|doctors)$"](31.15,121.35,31.30,121.60);
);
out center tags;
```

Common tag sets (pick one category per run):

| Category | Overpass filter |
| --- | --- |
| Clinic / doctor | `amenity=clinic`, `amenity=doctors`, `healthcare=clinic` |
| Hospital | `amenity=hospital` |
| School | `amenity=school`, `amenity=kindergarten` |
| Park | `leisure=park`, `leisure=garden` |
| Bus stop | `highway=bus_stop`, `public_transport=platform` |
| Library | `amenity=library` |

Convert the JSON result to CSV: `elements[].lat/lon` for nodes, `elements[].center.lat/lon` for ways and relations; set `id` from the OSM id (for example `n123`, `w456`), `name` from `tags.name` (fall back to `unnamed <category>`), `category` to the category you queried. Keep the query text and run date next to the CSV; they belong in the report.

OpenStreetMap is volunteer-maintained: a facility that exists may be untagged or missing, and a closed one may remain. Say this in the findings and, when the user has an official list, prefer it.

## Demand data

- Census or statistical population points / blocks, if the user or an open portal provides them: use the population field as `weight`.
- Gridded population products (for example WorldPop or GHSL) aggregated to grid-cell centroids: weight = population in the cell; thin the grid so one cell is one row.
- No population data: use neighbourhood, block or building-cluster centroids and either a rough population estimate or `weight` = 1 for plain counts. Never present a made-up weight as measured population.

## Candidate sites

Candidates come from the user, from vacant or public land layers, or from planning documents. If the user asks you to propose candidates yourself, place them at plausible gap locations (for example near the centroid of the underserved demand they would serve), label them clearly as synthetic, and never claim they are zoned or available.

## Quality checks before trusting the output

1. Plot the points (`--out` then open `map.svg` or `coverage.geojson`) and look for points in the sea, outside the study area, or piled on one spot.
2. Count facilities per category; compare with an official figure if one exists and note the difference.
3. Check that demand coordinates fall inside the study area and that weights are positive.
4. Recompute two or three nearest-facility distances by hand or in another tool.
5. Note the extraction date on every source.

## Reading thresholds

Common walking catchments are 500 m, 1,000 m and 1,500 m (roughly 6, 12 and 19 minutes at 80 m per minute). Official norms differ by service and country (school catchment distances, clinic planning standards, park service radii), so ask which standard applies before calling a threshold good or bad. The thresholds are screens: a neighbourhood just inside 1,000 m is not equally served as one 100 m from the door.

## Worked reading of the example

Fictional town, 3 clinics, 10 weighted neighbourhoods (total weight 9,250), 4 candidates, thresholds 500 / 1,000 / 1,500 m, candidate radius 1,000 m.

- Coverage: 44.3% of demand within 500 m, 63.8% within 1,000 m, 82.2% within 1,500 m.
- Nearest-facility distance: mean 829.7 m, median 756.9 m, weight-weighted mean 756.8 m, maximum 1,811.1 m.
- Underserved beyond 1,500 m: D6 West End (700, nearest F1 at 1,811.1 m) and D10 Riverbend (950, nearest F2 at 1,655.3 m); together 1,650 weight, 17.8% of demand.
- Gap at 1,000 m: 4 points and 3,350 weight (36.2%).
- Candidates: C1 Southgate newly covers D4 (1,100; 32.8% of the gap), C2 Westfield covers D6 (700; 20.9%), C3 Eastport covers D7 (600; 17.9%), C4 Northpoint covers nobody new (0; 0.0%) even though 1,300 weight sits within its radius — that demand is already within 1,000 m of existing clinics.
- Reading: C1 is the strongest single addition, and Riverbend (D10) stays uncovered by every candidate, so it needs its own site or a different threshold.

## Findings write-up checklist

- The question and the study area, in one sentence.
- The headline numbers: share covered at the main threshold, underserved demand, the top candidate(s) and the weight they would newly cover.
- The map (`map.svg`) and the report (`report.md`); GeoJSON for anyone who wants to open it in a GIS tool.
- Method limits: straight-line distance, greedy one-at-a-time ranking, no capacity or quality data.
- Sources and dates, and which facilities or demand data might be missing.
