# -*- coding: utf-8 -*-
"""Measure how well facilities cover demand points, find underserved areas and
shortlist candidate sites. Stdlib only.

Usage:
    python scripts/site_coverage.py --facilities facilities.csv --demand demand.csv
    python scripts/site_coverage.py --facilities f.csv --demand d.csv --candidates c.csv --radius 1000 --out reports/
    python scripts/site_coverage.py --facilities f.csv --demand d.csv --json

Inputs are CSV files with lat/lon columns in decimal degrees:
    facilities: id,name,lat,lon,category
    demand:     id,name,lat,lon,weight
    candidates: id,name,lat,lon
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
from pathlib import Path

EARTH_RADIUS_M = 6371008.8
METRES_PER_DEGREE = math.pi * EARTH_RADIUS_M / 180.0
DEFAULT_THRESHOLDS = "500,1000,1500"
UNDERSERVED_TABLE_LIMIT = 10

KINDS = {
    "facilities": {"required": ("id", "name", "lat", "lon"), "optional": ("category",)},
    "demand": {"required": ("id", "name", "lat", "lon"), "optional": ("weight",)},
    "candidates": {"required": ("id", "name", "lat", "lon"), "optional": ()},
}


class DataError(ValueError):
    pass


# ---------------------------------------------------------------------- inputs
def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def load_points(text: str, kind: str) -> list[dict]:
    spec = KINDS[kind]
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None:
        raise DataError(f"{kind} CSV is empty")
    headers = [(name or "").strip() for name in reader.fieldnames]
    missing = [name for name in spec["required"] if name not in headers]
    if missing:
        raise DataError(f"{kind} CSV is missing column(s): " + ", ".join(missing))
    allowed = spec["required"] + spec["optional"]
    unknown = [name for name in headers if name not in allowed]
    if unknown:
        raise DataError(f"{kind} CSV has unknown column(s): " + ", ".join(unknown))
    points: list[dict] = []
    seen: set[str] = set()
    for line_no, raw in enumerate(reader, start=2):
        extra = raw.pop(None, None)
        if extra:
            raise DataError(f"{kind} CSV row {line_no}: more values than the header columns")
        record = {(key or "").strip(): (value or "").strip() for key, value in raw.items() if key is not None}
        if not any(record.values()):
            continue
        pid = record.get("id", "")
        name = record.get("name", "")
        if not pid:
            raise DataError(f"{kind} CSV row {line_no}: 'id' is empty")
        if pid in seen:
            raise DataError(f"{kind} CSV row {line_no}: duplicate id '{pid}'")
        seen.add(pid)
        if not name:
            raise DataError(f"{kind} CSV row {line_no}: 'name' is empty")
        try:
            lat = float(record.get("lat", ""))
            lon = float(record.get("lon", ""))
        except ValueError:
            raise DataError(f"{kind} CSV row {line_no}: lat and lon must be numbers") from None
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise DataError(f"{kind} CSV row {line_no}: lat and lon must be finite numbers")
        if not -90.0 <= lat <= 90.0:
            raise DataError(f"{kind} CSV row {line_no}: latitude {lat:g} is outside -90..90")
        if not -180.0 <= lon <= 180.0:
            raise DataError(f"{kind} CSV row {line_no}: longitude {lon:g} is outside -180..180")
        point = {"id": pid, "name": name, "lat": lat, "lon": lon}
        if kind == "facilities":
            point["category"] = record.get("category", "") or "facility"
        elif kind == "demand":
            raw_weight = record.get("weight", "")
            if raw_weight == "":
                weight = 1.0
            else:
                try:
                    weight = float(raw_weight)
                except ValueError:
                    raise DataError(f"{kind} CSV row {line_no}: weight '{raw_weight}' is not a number") from None
                if not math.isfinite(weight) or weight < 0:
                    raise DataError(f"{kind} CSV row {line_no}: weight must be a finite number of 0 or more")
            point["weight"] = weight
        points.append(point)
    if not points:
        raise DataError(f"{kind} CSV has no data rows")
    return points


def parse_thresholds(text: str) -> list[float]:
    values: list[float] = []
    for token in text.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            value = float(token)
        except ValueError:
            raise DataError(f"threshold '{token}' is not a number") from None
        if not math.isfinite(value) or value <= 0:
            raise DataError(f"threshold '{token}' must be greater than zero")
        values.append(value)
    if not values:
        raise DataError("at least one distance threshold is required")
    return sorted(set(values))


# ---------------------------------------------------------------------- analysis
def _share(part_weight: float, part_points: int, total_weight: float, total_points: int) -> float:
    if total_weight > 0:
        return part_weight / total_weight * 100.0
    return part_points / total_points * 100.0 if total_points else 0.0


def analyze(facilities: list[dict], demand: list[dict], thresholds: list[float],
            candidates: list[dict] | None = None, radius: float | None = None) -> dict:
    if not facilities:
        raise DataError("at least one facility is required")
    if not demand:
        raise DataError("at least one demand point is required")
    thresholds = sorted(set(float(t) for t in thresholds))
    if not thresholds or any((not math.isfinite(t)) or t <= 0 for t in thresholds):
        raise DataError("distance thresholds must be finite numbers greater than zero")
    if candidates is not None:
        if radius is None:
            radius = thresholds[-1]
        if not math.isfinite(radius) or radius <= 0:
            raise DataError("candidate radius must be a finite number greater than zero")

    total_weight = sum(d["weight"] for d in demand)
    rows: list[dict] = []
    for d in demand:
        best_m = math.inf
        best_f = None
        for f in facilities:
            dist = haversine_m(d["lat"], d["lon"], f["lat"], f["lon"])
            if dist < best_m - 1e-9 or (abs(dist - best_m) <= 1e-9 and best_f is not None and f["id"] < best_f["id"]):
                best_m, best_f = dist, f
        rows.append({**d, "nearest_id": best_f["id"], "nearest_name": best_f["name"], "nearest_m": best_m})

    n = len(rows)
    coverage = []
    for threshold in thresholds:
        within = [r for r in rows if r["nearest_m"] <= threshold + 1e-9]
        weight_within = sum(r["weight"] for r in within)
        coverage.append({
            "threshold_m": threshold,
            "points": len(within),
            "weight": weight_within,
            "share_pct": _share(weight_within, len(within), total_weight, n),
        })

    distances = sorted(r["nearest_m"] for r in rows)
    median = distances[n // 2] if n % 2 else (distances[n // 2 - 1] + distances[n // 2]) / 2.0
    weighted_mean = (sum(r["weight"] * r["nearest_m"] for r in rows) / total_weight) if total_weight > 0 else None
    distance_summary = {
        "mean_m": sum(distances) / n,
        "weighted_mean_m": weighted_mean,
        "median_m": median,
        "max_m": distances[-1],
    }

    max_threshold = thresholds[-1]
    underserved = sorted(
        ({key: r[key] for key in ("id", "name", "weight", "nearest_id", "nearest_name", "nearest_m")}
         for r in rows if r["nearest_m"] > max_threshold + 1e-9),
        key=lambda r: (-r["nearest_m"], r["id"]),
    )

    candidate_block = None
    if candidates is not None:
        gap_rows = [r for r in rows if r["nearest_m"] > radius + 1e-9]
        gap_weight = sum(r["weight"] for r in gap_rows)
        gap_points = len(gap_rows)
        ranking = []
        for c in candidates:
            newly_weight = 0.0
            newly_points = 0
            within_weight = 0.0
            within_points = 0
            for r in rows:
                dist = haversine_m(c["lat"], c["lon"], r["lat"], r["lon"])
                if dist <= radius + 1e-9:
                    within_weight += r["weight"]
                    within_points += 1
                    if r["nearest_m"] > radius + 1e-9:
                        newly_weight += r["weight"]
                        newly_points += 1
            ranking.append({
                "id": c["id"], "name": c["name"], "lat": c["lat"], "lon": c["lon"],
                "newly_covered_points": newly_points, "newly_covered_weight": newly_weight,
                "within_points": within_points, "within_weight": within_weight,
                "gap_share_pct": _share(newly_weight, newly_points, gap_weight, gap_points) if gap_points else None,
            })
        ranking.sort(key=lambda r: (-r["newly_covered_weight"], -r["newly_covered_points"], -r["within_weight"], r["id"]))
        for index, item in enumerate(ranking, start=1):
            item["rank"] = index
        candidate_block = {
            "radius_m": radius,
            "gap_points": gap_points,
            "gap_weight": gap_weight,
            "gap_share_pct": _share(gap_weight, gap_points, total_weight, n),
            "ranking": ranking,
        }

    return {
        "facilities": [dict(f) for f in facilities],
        "demand_points": n,
        "total_weight": total_weight,
        "thresholds": thresholds,
        "distance_summary": distance_summary,
        "coverage": coverage,
        "underserved": underserved,
        "candidates": candidate_block,
        "demand": rows,
    }


# ---------------------------------------------------------------------- report
def _fmt_num(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _fmt_m(value: float) -> str:
    return _fmt_num(round(value, 1)) + " m"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def format_markdown(result: dict) -> str:
    facilities = result["facilities"]
    ds = result["distance_summary"]
    thresholds = result["thresholds"]
    n = result["demand_points"]
    total_weight = result["total_weight"]

    lines = ["# Facility coverage report", ""]
    categories = ", ".join(sorted({f["category"] for f in facilities}))
    lines.append(f"Facilities: {len(facilities)} ({categories}) | Demand points: {n} | "
                 f"Total demand weight: {_fmt_num(total_weight)}")
    lines.append("")

    lines.append("## Coverage by distance threshold")
    lines.append("")
    lines.append("| Threshold | Demand points within | Weight within | Share of demand | Points beyond |")
    lines.append("| --- | --- | --- | --- | --- |")
    for item in result["coverage"]:
        beyond = n - item["points"]
        lines.append(f"| {_fmt_m(item['threshold_m'])} | {item['points']} of {n} | {_fmt_num(item['weight'])} | "
                     f"{item['share_pct']:.1f}% | {beyond} |")
    lines.append("")

    lines.append("## Distance to nearest facility")
    lines.append("")
    lines.append(f"- Mean: {_fmt_m(ds['mean_m'])}; median: {_fmt_m(ds['median_m'])}; maximum: {_fmt_m(ds['max_m'])}")
    if ds["weighted_mean_m"] is not None:
        lines.append(f"- Weight-weighted mean: {_fmt_m(ds['weighted_mean_m'])}")
    lines.append("")

    max_label = _fmt_m(thresholds[-1])
    lines.append(f"## Underserved demand points (beyond {max_label})")
    lines.append("")
    underserved = result["underserved"]
    if not underserved:
        lines.append(f"- Every demand point is within {max_label} of a facility.")
    else:
        gap_weight = sum(u["weight"] for u in underserved)
        share = _share(gap_weight, len(underserved), total_weight, n)
        lines.append(f"{len(underserved)} of {n} demand points are beyond {max_label}, carrying "
                     f"{_fmt_num(gap_weight)} weight ({share:.1f}% of demand).")
        shown = underserved[:UNDERSERVED_TABLE_LIMIT]
        if len(underserved) > len(shown):
            lines.append("")
            lines.append(f"Showing the {len(shown)} farthest of {len(underserved)}.")
        lines.append("")
        lines.append("| Demand point | Weight | Nearest facility | Distance |")
        lines.append("| --- | --- | --- | --- |")
        for u in shown:
            lines.append(f"| {u['id']} {_cell(u['name'])} | {_fmt_num(u['weight'])} | "
                         f"{u['nearest_id']} {_cell(u['nearest_name'])} | {_fmt_m(u['nearest_m'])} |")
    lines.append("")

    block = result["candidates"]
    if block is not None:
        radius_label = _fmt_m(block["radius_m"])
        lines.append(f"## Candidate sites (radius {radius_label})")
        lines.append("")
        lines.append(f"Current gap: {block['gap_points']} demand point(s) and {_fmt_num(block['gap_weight'])} weight "
                     f"({block['gap_share_pct']:.1f}% of demand) are beyond {radius_label} of every existing facility.")
        lines.append("")
        if block["ranking"]:
            lines.append("| Rank | Candidate | Newly covered weight | New demand points | Weight within radius | Share of gap closed |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for item in block["ranking"]:
                share = "n/a" if item["gap_share_pct"] is None else f"{item['gap_share_pct']:.1f}%"
                lines.append(f"| {item['rank']} | {item['id']} {_cell(item['name'])} | "
                             f"{_fmt_num(item['newly_covered_weight'])} | {item['newly_covered_points']} | "
                             f"{_fmt_num(item['within_weight'])} | {share} |")
        else:
            lines.append("- No candidate sites were supplied.")
        lines.append("")

    lines.append("## Method")
    lines.append("")
    lines.append("- Distances are great-circle (haversine) straight-line metres, not travel distance along a road or path network.")
    lines.append("- A demand point is covered at a threshold when its nearest facility is within that distance. "
                 "Weights default to 1 per point (unweighted counts).")
    lines.append("- Candidate ranking is greedy: each candidate is scored alone by the weight it would newly bring within "
                 "the radius. Combinations are not optimized; to test a chosen set, add the sites to the facilities file and run again.")
    lines.append("- Results inherit the completeness and date of the input coordinates; state the data source when reporting.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- map
SVG_WIDTH = 880
SVG_HEIGHT = 660
MARGIN_LEFT = 70
MARGIN_RIGHT = 70
MARGIN_TOP = 96
MARGIN_BOTTOM = 84
NICE_BAR_METRES = (50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000)
COLOR_FACILITY = "#1f5fa8"
COLOR_COVERED = "#2e8b57"
COLOR_UNDERSERVED = "#c0392b"
COLOR_CANDIDATE = "#e08a00"


def _xml(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def render_svg(result: dict) -> str:
    facilities = result["facilities"]
    demand = result["demand"]
    block = result["candidates"]
    candidates = block["ranking"] if block else []
    max_threshold = result["thresholds"][-1]

    all_points = [(p["lat"], p["lon"]) for p in facilities] + [(p["lat"], p["lon"]) for p in demand] + \
                 [(p["lat"], p["lon"]) for p in candidates]
    lat0 = sum(lat for lat, _ in all_points) / len(all_points)
    lon0 = sum(lon for _, lon in all_points) / len(all_points)
    kx = math.cos(math.radians(lat0)) * METRES_PER_DEGREE
    ky = METRES_PER_DEGREE
    local = [((lon - lon0) * kx, (lat - lat0) * ky) for lat, lon in all_points]
    min_x, max_x = min(x for x, _ in local), max(x for x, _ in local)
    min_y, max_y = min(y for _, y in local), max(y for _, y in local)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    avail_w = SVG_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    avail_h = SVG_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM
    scale = min(avail_w / span_x, avail_h / span_y)
    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0

    def project(lat: float, lon: float) -> tuple[float, float]:
        x_m = (lon - lon0) * kx
        y_m = (lat - lat0) * ky
        px = SVG_WIDTH / 2.0 + (x_m - center_x) * scale
        py = MARGIN_TOP + avail_h / 2.0 - (y_m - center_y) * scale
        return px, py

    covered_share = result["coverage"][-1]["share_pct"]
    els: list[str] = [
        f'<rect x="0" y="0" width="{SVG_WIDTH}" height="{SVG_HEIGHT}" fill="#fbfaf7"/>',
        f'<text x="{MARGIN_LEFT}" y="32" font-size="19" font-weight="bold" fill="#222">Facility coverage map</text>',
        f'<text x="{MARGIN_LEFT}" y="53" font-size="12" fill="#555">Demand points within '
        f'{_fmt_m(max_threshold)} of a facility: {covered_share:.1f}% of demand '
        f'({len(facilities)} facilities, {result["demand_points"]} demand points)</text>',
    ]

    # legend
    ly = 76
    x = MARGIN_LEFT
    els.append(f'<rect x="{x - 6}" y="{ly - 6}" width="12" height="12" fill="{COLOR_FACILITY}" stroke="#fff" stroke-width="1.5"/>')
    els.append(f'<text x="{x + 12}" y="{ly + 4}" font-size="12" fill="#333">Facility</text>')
    x += 112
    els.append(f'<circle cx="{x}" cy="{ly}" r="5.5" fill="{COLOR_COVERED}" stroke="#fff" stroke-width="1"/>')
    els.append(f'<text x="{x + 12}" y="{ly + 4}" font-size="12" fill="#333">Demand within {_fmt_m(max_threshold)}</text>')
    x += 200
    els.append(f'<circle cx="{x}" cy="{ly}" r="5.5" fill="{COLOR_UNDERSERVED}" stroke="#fff" stroke-width="1"/>')
    els.append(f'<text x="{x + 12}" y="{ly + 4}" font-size="12" fill="#333">Demand beyond {_fmt_m(max_threshold)}</text>')
    if candidates:
        x += 196
        els.append(f'<polygon points="{x},{ly - 7} {x + 7},{ly} {x},{ly + 7} {x - 7},{ly}" fill="{COLOR_CANDIDATE}" stroke="#fff" stroke-width="1"/>')
        els.append(f'<text x="{x + 12}" y="{ly + 4}" font-size="12" fill="#333">Candidate site</text>')

    els.append(f'<rect x="{MARGIN_LEFT}" y="{MARGIN_TOP}" width="{avail_w}" height="{avail_h}" fill="#ffffff" '
               f'stroke="#d8d4cc" stroke-width="1"/>')

    max_weight = max(d["weight"] for d in demand)
    for d in demand:
        px, py = project(d["lat"], d["lon"])
        radius = 5.0 if max_weight <= 0 else 4.0 + 6.0 * math.sqrt(d["weight"] / max_weight)
        covered = d["nearest_m"] <= max_threshold + 1e-9
        fill = COLOR_COVERED if covered else COLOR_UNDERSERVED
        els.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{radius:.1f}" fill="{fill}" fill-opacity="0.82" stroke="#fff" stroke-width="1.2"/>')
        els.append(f'<text x="{px + radius + 3:.1f}" y="{py + 4:.1f}" font-size="11" fill="#555" stroke="#fff" '
                   f'stroke-width="3" paint-order="stroke">{_xml(d["id"])}</text>')

    for f in facilities:
        px, py = project(f["lat"], f["lon"])
        els.append(f'<rect x="{px - 7:.1f}" y="{py - 7:.1f}" width="14" height="14" rx="2" fill="{COLOR_FACILITY}" stroke="#fff" stroke-width="1.5"/>')
        els.append(f'<text x="{px:.1f}" y="{py + 22:.1f}" font-size="12" font-weight="bold" fill="#173f70" stroke="#fff" '
                   f'stroke-width="3" paint-order="stroke" text-anchor="middle">{_xml(f["name"])}</text>')

    for c in candidates:
        px, py = project(c["lat"], c["lon"])
        els.append(f'<polygon points="{px:.1f},{py - 9:.1f} {px + 9:.1f},{py:.1f} {px:.1f},{py + 9:.1f} {px - 9:.1f},{py:.1f}" '
                   f'fill="{COLOR_CANDIDATE}" fill-opacity="0.9" stroke="#fff" stroke-width="1.5"/>')
        els.append(f'<text x="{px + 13:.1f}" y="{py + 4:.1f}" font-size="12" font-weight="bold" fill="#8a5a00" stroke="#fff" '
                   f'stroke-width="3" paint-order="stroke">{_xml(c["id"])}</text>')

    # north arrow
    nx, ny = SVG_WIDTH - MARGIN_RIGHT - 20, MARGIN_TOP + 16
    els.append(f'<line x1="{nx}" y1="{ny + 24}" x2="{nx}" y2="{ny + 6}" stroke="#444" stroke-width="1.6"/>')
    els.append(f'<polygon points="{nx},{ny} {nx - 5},{ny + 9} {nx + 5},{ny + 9}" fill="#444"/>')
    els.append(f'<text x="{nx}" y="{ny + 40}" font-size="11" fill="#444" text-anchor="middle">N</text>')

    # scale bar
    target_m = 140.0 / scale
    bar_m = next((m for m in reversed(NICE_BAR_METRES) if m <= target_m), NICE_BAR_METRES[0])
    bar_px = bar_m * scale
    bx, by = MARGIN_LEFT, SVG_HEIGHT - 28
    els.append(f'<line x1="{bx}" y1="{by}" x2="{bx + bar_px:.1f}" y2="{by}" stroke="#333" stroke-width="2"/>')
    els.append(f'<line x1="{bx}" y1="{by - 5}" x2="{bx}" y2="{by + 5}" stroke="#333" stroke-width="2"/>')
    els.append(f'<line x1="{bx + bar_px:.1f}" y1="{by - 5}" x2="{bx + bar_px:.1f}" y2="{by + 5}" stroke="#333" stroke-width="2"/>')
    els.append(f'<text x="{bx + bar_px / 2:.1f}" y="{by - 8}" font-size="11" fill="#333" text-anchor="middle">{_fmt_num(bar_m)} m</text>')

    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{SVG_WIDTH}" height="{SVG_HEIGHT}" '
            f'viewBox="0 0 {SVG_WIDTH} {SVG_HEIGHT}" font-family="Segoe UI, Arial, sans-serif">')
    return "\n".join([head, *els, "</svg>"]) + "\n"


# ---------------------------------------------------------------------- geojson
def build_geojson(result: dict) -> dict:
    max_threshold = result["thresholds"][-1]
    features = []
    for f in result["facilities"]:
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [f["lon"], f["lat"]]},
            "properties": {"kind": "facility", "id": f["id"], "name": f["name"], "category": f["category"]},
        })
    for d in result["demand"]:
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [d["lon"], d["lat"]]},
            "properties": {
                "kind": "demand", "id": d["id"], "name": d["name"], "weight": d["weight"],
                "nearest_id": d["nearest_id"], "nearest_m": round(d["nearest_m"], 1),
                "covered_at_max_threshold": d["nearest_m"] <= max_threshold + 1e-9,
            },
        })
    block = result["candidates"]
    if block:
        for c in block["ranking"]:
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                "properties": {
                    "kind": "candidate", "id": c["id"], "name": c["name"], "rank": c["rank"],
                    "newly_covered_weight": c["newly_covered_weight"],
                },
            })
    return {"type": "FeatureCollection", "features": features}


# ---------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Facility coverage, access gaps and candidate site shortlist from CSV point files.")
    parser.add_argument("--facilities", required=True, help="CSV: id,name,lat,lon,category")
    parser.add_argument("--demand", required=True, help="CSV: id,name,lat,lon,weight")
    parser.add_argument("--thresholds", default=DEFAULT_THRESHOLDS, help="comma-separated distances in metres (default 500,1000,1500)")
    parser.add_argument("--category", help="only use facilities with this category (case-insensitive)")
    parser.add_argument("--candidates", help="CSV of candidate sites: id,name,lat,lon")
    parser.add_argument("--radius", type=float, help="service radius in metres for candidate scoring (default: largest threshold)")
    parser.add_argument("--out", help="directory to write report.md, map.svg and coverage.geojson into")
    parser.add_argument("--json", action="store_true", help="print the result as JSON instead of the report")
    args = parser.parse_args(argv)
    try:
        facilities = load_points(Path(args.facilities).read_text(encoding="utf-8"), "facilities")
        demand = load_points(Path(args.demand).read_text(encoding="utf-8"), "demand")
        candidates = load_points(Path(args.candidates).read_text(encoding="utf-8"), "candidates") if args.candidates else None
        thresholds = parse_thresholds(args.thresholds)
        if args.radius is not None and candidates is None:
            raise DataError("--radius needs --candidates")
        if args.category:
            wanted = args.category.strip().lower()
            available = sorted({f["category"] for f in facilities})
            facilities = [f for f in facilities if f["category"].lower() == wanted]
            if not facilities:
                raise DataError(f"no facilities in category '{args.category}' (available: {', '.join(available)})")
        result = analyze(facilities, demand, thresholds, candidates=candidates, radius=args.radius)
    except OSError as exc:
        print(f"error: cannot read input: {exc}")
        return 2
    except DataError as exc:
        print(f"error: {exc}")
        return 2

    report = format_markdown(result)
    map_svg = render_svg(result)
    geojson = build_geojson(result)
    if args.out:
        try:
            out_dir = Path(args.out)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "report.md").write_text(report, encoding="utf-8")
            (out_dir / "map.svg").write_text(map_svg, encoding="utf-8")
            (out_dir / "coverage.geojson").write_text(json.dumps(geojson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write to {args.out}: {exc}")
            return 2

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.json:
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(report)
        if args.out:
            sys.stdout.write(f"\nWrote {args.out}/report.md, {args.out}/map.svg and {args.out}/coverage.geojson.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
