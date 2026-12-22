---
name: urban-spatial-analysis
description: "Assess public facility coverage, access gaps and candidate sites from latitude/longitude point data: distances to the nearest facility, coverage shares at distance thresholds, underserved areas, a ranked shortlist of new sites, plus a report, an SVG map and GeoJSON. Use when asked to analyze public facility coverage or transport accessibility, find underserved areas, shortlist sites for a new school, clinic, park or station, or work with maps, OpenStreetMap or geospatial data for urban planning."
license: Apache-2.0
---

# Urban Spatial Analysis

Turn facility and demand locations into a defensible coverage assessment: how much demand is within reach, who is left out, which candidate sites close the most of the gap, and a map plus data files to show it.

## Workflow

1. **Define the service and the demand.** Confirm: which facility category is being assessed (schools, clinics, parks, bus stops), what counts as within reach (distance thresholds such as 500 / 1,000 / 1,500 m), where demand sits and how it is weighted (residents, households, students), and the candidate sites if the task is a site shortlist. State every assumption.
2. **Collect public geospatial data.** Use OpenStreetMap (Overpass API or a public GIS MCP server), census population points, or the user's own files. Record source, query or URL, extraction date and coordinate system. The script expects WGS84 latitude/longitude in decimal degrees. Save three CSVs in the shape of the example assets:
   - facilities: `id,name,lat,lon,category`
   - demand: `id,name,lat,lon,weight`
   - candidates: `id,name,lat,lon`
   `references/data-sources.md` has Overpass query templates, coordinate rules and data-quality checks.
3. **Run the analysis:**
   ```bash
   python scripts/site_coverage.py --facilities facilities.csv --demand demand.csv --thresholds 500,1000,1500
   python scripts/site_coverage.py --facilities f.csv --demand d.csv --candidates c.csv --radius 1000 --out reports/
   python scripts/site_coverage.py --facilities f.csv --demand d.csv --category school --json
   ```
   `--out DIR` writes `report.md`, `map.svg` and `coverage.geojson`. Exit code 2 with `error: ...` means an input file is invalid (missing or unknown column, coordinate out of range, duplicate id, bad weight) or an option is inconsistent.
4. **Verify before reporting.** Open `map.svg` or the GeoJSON in a GIS viewer and check the points land where they should; independently recompute two or three nearest-facility distances; look for missing facilities (an untagged clinic is common in OpenStreetMap) and say that the result inherits the completeness of the source.
5. **Report the findings, not just the numbers.** Lead with the answer to the question asked: share of demand within reach at each threshold, the underserved areas and the weight they hold, and for a shortlist the ranked candidates with the weight each would newly cover. Include the map, the limits of the method (straight-line distance, greedy single-site ranking), the data source and date, and what would change the conclusion (route distance, facility capacity, land availability, planned facilities).

## Rules

- Distances are straight-line great-circle metres. Say so. Walking or travel accessibility needs network routing or a service-area tool; never present straight-line coverage as travel time.
- Category matching is exact and case-insensitive (`--category clinic`); check the category values actually present in the facilities file before filtering.
- Candidate ranking is greedy: each site is scored alone by the demand it would newly bring within the radius. Two moderate sites can beat one strong site; when the question is which combination, add the chosen sites to the facilities file and run again.
- Do not claim facility quality, capacity or opening hours; the analysis only knows location.
- Never invent coordinates. If a facility's position is unknown, leave it out and say how many were left out.
- State the data source and extraction date in the report; OpenStreetMap coverage varies by city and undercounts some public facilities.
- Weights are part of the analysis, not decoration: report weighted shares when weights are supplied and say what they represent.

## Resources

- `scripts/site_coverage.py` — stdlib analyzer and map maker: `--help` lists options; validates inputs and exits 2 with a specific message on bad data.
- `scripts/test_site_coverage.py` — 24 unit tests (haversine distances, example numbers, candidate ranking, edge cases, validation, SVG/GeoJSON, CLI).
- `assets/example-facilities.csv`, `assets/example-demand.csv`, `assets/example-candidates.csv` — fictional town with 3 clinics, 10 weighted neighbourhoods and 4 candidate sites, laid out so the sample outputs can be checked by hand.
- `references/data-sources.md` — pulling facilities and demand from OpenStreetMap, public GIS tools and population grids; Overpass templates; coordinate and quality checks; how to interpret thresholds; the findings write-up checklist.
