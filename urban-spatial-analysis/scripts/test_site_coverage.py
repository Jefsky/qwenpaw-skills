# -*- coding: utf-8 -*-
"""Tests for site_coverage.py. Run: python -m unittest scripts.test_site_coverage -v"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import site_coverage as sc

ASSETS = HERE.parent / "assets"
FAC = sc.load_points((ASSETS / "example-facilities.csv").read_text(encoding="utf-8"), "facilities")
DEM = sc.load_points((ASSETS / "example-demand.csv").read_text(encoding="utf-8"), "demand")
CAN = sc.load_points((ASSETS / "example-candidates.csv").read_text(encoding="utf-8"), "candidates")
THRESH = [500.0, 1000.0, 1500.0]


def build(candidates=CAN, radius=1000.0, thresholds=THRESH, facilities=FAC, demand=DEM):
    return sc.analyze(facilities, demand, thresholds, candidates=candidates, radius=radius)


class HaversineTests(unittest.TestCase):
    def test_one_degree_of_latitude(self):
        self.assertAlmostEqual(sc.haversine_m(0, 0, 1, 0), 111194.9, delta=1.0)

    def test_one_degree_of_longitude_at_equator(self):
        self.assertAlmostEqual(sc.haversine_m(0, 0, 0, 1), 111194.9, delta=1.0)

    def test_longitude_shrinks_with_latitude(self):
        self.assertAlmostEqual(sc.haversine_m(60, 0, 60, 1), 111194.9 * 0.5, delta=60.0)

    def test_zero_distance_and_symmetry(self):
        self.assertEqual(sc.haversine_m(31.23, 121.47, 31.23, 121.47), 0.0)
        self.assertAlmostEqual(sc.haversine_m(31.23, 121.47, 31.24, 121.48),
                               sc.haversine_m(31.24, 121.48, 31.23, 121.47))


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.result = build()
        self.demand = {d["id"]: d for d in self.result["demand"]}

    def test_coverage_by_threshold(self):
        self.assertEqual(self.result["demand_points"], 10)
        self.assertEqual(self.result["total_weight"], 9250.0)
        self.assertEqual([c["points"] for c in self.result["coverage"]], [4, 6, 8])
        self.assertEqual([c["weight"] for c in self.result["coverage"]], [4100.0, 5900.0, 7600.0])
        self.assertEqual([round(c["share_pct"], 1) for c in self.result["coverage"]], [44.3, 63.8, 82.2])

    def test_nearest_facility(self):
        expected = {"D1": ("F1", 70.75), "D2": ("F1", 100.0), "D3": ("F2", 94.3), "D4": ("F1", 1303.82),
                    "D5": ("F3", 608.29), "D6": ("F1", 1811.06), "D7": ("F2", 1431.79), "D8": ("F2", 905.55),
                    "D9": ("F3", 316.16), "D10": ("F2", 1655.29)}
        for did, (fid, dist) in expected.items():
            self.assertEqual(self.demand[did]["nearest_id"], fid, did)
            self.assertAlmostEqual(self.demand[did]["nearest_m"], dist, delta=0.02, msg=did)

    def test_distance_summary(self):
        ds = self.result["distance_summary"]
        self.assertAlmostEqual(ds["mean_m"], 829.702, delta=0.01)
        self.assertAlmostEqual(ds["median_m"], 756.92, delta=0.01)
        self.assertAlmostEqual(ds["weighted_mean_m"], 756.775, delta=0.01)
        self.assertAlmostEqual(ds["max_m"], 1811.064, delta=0.01)

    def test_underserved(self):
        self.assertEqual([u["id"] for u in self.result["underserved"]], ["D6", "D10"])
        self.assertEqual([u["weight"] for u in self.result["underserved"]], [700.0, 950.0])

    def test_candidate_ranking(self):
        block = self.result["candidates"]
        self.assertEqual(block["radius_m"], 1000.0)
        self.assertEqual((block["gap_points"], block["gap_weight"]), (4, 3350.0))
        self.assertAlmostEqual(block["gap_share_pct"], 36.22, places=2)
        ranking = block["ranking"]
        self.assertEqual([c["id"] for c in ranking], ["C1", "C2", "C3", "C4"])
        self.assertEqual([c["rank"] for c in ranking], [1, 2, 3, 4])
        self.assertEqual([c["newly_covered_weight"] for c in ranking], [1100.0, 700.0, 600.0, 0.0])
        self.assertEqual([c["newly_covered_points"] for c in ranking], [1, 1, 1, 0])
        self.assertEqual([c["within_weight"] for c in ranking], [1100.0, 700.0, 600.0, 1300.0])
        self.assertEqual([c["within_points"] for c in ranking], [1, 1, 1, 2])
        self.assertAlmostEqual(ranking[0]["gap_share_pct"], 32.84, places=2)
        self.assertEqual(ranking[3]["gap_share_pct"], 0.0)

    def test_default_radius_is_largest_threshold(self):
        result = sc.analyze(FAC, DEM, THRESH, candidates=CAN)
        self.assertEqual(result["candidates"]["radius_m"], 1500.0)
        self.assertIsNone(sc.analyze(FAC, DEM, THRESH)["candidates"])


class MarkdownTests(unittest.TestCase):
    def test_report_sections(self):
        report = sc.format_markdown(build())
        self.assertTrue(report.startswith("# Facility coverage report\n"))
        self.assertIn("Facilities: 3 (clinic) | Demand points: 10 | Total demand weight: 9,250", report)
        self.assertIn("| 500 m | 4 of 10 | 4,100 | 44.3% | 6 |", report)
        self.assertIn("| 1,000 m | 6 of 10 | 5,900 | 63.8% | 4 |", report)
        self.assertIn("| 1,500 m | 8 of 10 | 7,600 | 82.2% | 2 |", report)
        self.assertIn("- Mean: 829.7 m; median: 756.9 m; maximum: 1,811.1 m", report)
        self.assertIn("- Weight-weighted mean: 756.8 m", report)
        self.assertIn("## Underserved demand points (beyond 1,500 m)", report)
        self.assertIn("| D6 West End | 700 | F1 Riverside Clinic | 1,811.1 m |", report)
        self.assertIn("| D10 Riverbend | 950 | F2 Eastside Clinic | 1,655.3 m |", report)
        self.assertIn("## Candidate sites (radius 1,000 m)", report)
        self.assertIn("Current gap: 4 demand point(s) and 3,350 weight (36.2% of demand)", report)
        self.assertIn("| 1 | C1 Southgate | 1,100 | 1 | 1,100 | 32.8% |", report)
        self.assertIn("| 4 | C4 Northpoint | 0 | 0 | 1,300 | 0.0% |", report)
        self.assertIn("## Method", report)

    def test_no_candidates_section_is_omitted(self):
        report = sc.format_markdown(build(candidates=None))
        self.assertNotIn("Candidate sites", report)
        self.assertEqual(report.count("## "), 4)

    def test_all_covered_message(self):
        fac = [{"id": "F1", "name": "Only", "lat": 0.0, "lon": 0.0, "category": "clinic"}]
        dem = [{"id": "D1", "name": "Near", "lat": 0.0, "lon": 0.001, "weight": 1.0}]
        result = sc.analyze(fac, dem, [500.0], candidates=[{"id": "C1", "name": "Cand", "lat": 0.0, "lon": 0.001}])
        report = sc.format_markdown(result)
        self.assertIn("- Every demand point is within 500 m of a facility.", report)
        self.assertEqual(result["candidates"]["gap_points"], 0)
        self.assertIsNone(result["candidates"]["ranking"][0]["gap_share_pct"])
        self.assertIn("| n/a |", report)
        self.assertIn("(0.0% of demand)", report)


class EdgeTests(unittest.TestCase):
    def test_nearest_tie_breaks_by_facility_id(self):
        facs = [{"id": "FB", "name": "B", "lat": 0.0, "lon": 0.0, "category": "c"},
                {"id": "FA", "name": "A", "lat": 0.0, "lon": 0.0, "category": "c"}]
        dem = [{"id": "D", "name": "d", "lat": 0.0, "lon": 0.0, "weight": 1.0}]
        result = sc.analyze(facs, dem, [500.0])
        self.assertEqual(result["demand"][0]["nearest_id"], "FA")

    def test_weight_column_defaults_to_one(self):
        fac = sc.load_points("id,name,lat,lon\nF1,One,0,0\n", "facilities")
        dem = sc.load_points("id,name,lat,lon\nD1,A,0,0.004\nD2,B,0,0.02\n", "demand")
        self.assertEqual(fac[0]["category"], "facility")
        self.assertEqual([d["weight"] for d in dem], [1.0, 1.0])
        result = sc.analyze(fac, dem, [500.0])
        self.assertEqual(result["coverage"][0]["points"], 1)
        self.assertAlmostEqual(result["coverage"][0]["share_pct"], 50.0)

    def test_zero_weights_fall_back_to_counts(self):
        fac = [{"id": "F1", "name": "One", "lat": 0.0, "lon": 0.0, "category": "c"}]
        dem = [{"id": "D1", "name": "A", "lat": 0.0, "lon": 0.0, "weight": 0.0},
               {"id": "D2", "name": "B", "lat": 0.0, "lon": 0.02, "weight": 0.0}]
        result = sc.analyze(fac, dem, [500.0])
        self.assertEqual(result["total_weight"], 0.0)
        self.assertIsNone(result["distance_summary"]["weighted_mean_m"])
        self.assertAlmostEqual(result["coverage"][0]["share_pct"], 50.0)
        self.assertNotIn("Weight-weighted mean", sc.format_markdown(result))

    def test_parse_thresholds(self):
        self.assertEqual(sc.parse_thresholds("1500, 500, 500"), [500.0, 1500.0])
        with self.assertRaises(sc.DataError) as ctx:
            sc.parse_thresholds("500,abc")
        self.assertIn("not a number", str(ctx.exception))
        with self.assertRaises(sc.DataError) as ctx:
            sc.parse_thresholds("0")
        self.assertIn("greater than zero", str(ctx.exception))
        with self.assertRaises(sc.DataError) as ctx:
            sc.parse_thresholds(" , ")
        self.assertIn("at least one", str(ctx.exception))


class ValidationTests(unittest.TestCase):
    def assert_points_error(self, text: str, kind: str, fragment: str):
        with self.assertRaises(sc.DataError) as ctx:
            sc.load_points(text, kind)
        self.assertIn(fragment, str(ctx.exception))

    def test_load_points_errors(self):
        self.assert_points_error("", "facilities", "empty")
        self.assert_points_error("id,name,lat\nF1,One,0\n", "facilities", "missing column")
        self.assert_points_error("id,name,lat,lon,extra\nF1,One,0,0,x\n", "facilities", "unknown column")
        self.assert_points_error("id,name,lat,lon\nF1,One,0,0,x\n", "facilities", "more values")
        self.assert_points_error("id,name,lat,lon\n,One,0,0\n", "facilities", "'id' is empty")
        self.assert_points_error("id,name,lat,lon\nF1,One,0,0\nF1,Two,1,1\n", "facilities", "duplicate id")
        self.assert_points_error("id,name,lat,lon\nF1,,0,0\n", "facilities", "'name' is empty")
        self.assert_points_error("id,name,lat,lon\nF1,One,north,0\n", "facilities", "lat and lon must be numbers")
        self.assert_points_error("id,name,lat,lon\nF1,One,95,0\n", "facilities", "outside -90..90")
        self.assert_points_error("id,name,lat,lon\nF1,One,0,200\n", "facilities", "outside -180..180")
        self.assert_points_error("id,name,lat,lon,weight\nD1,A,0,0,heavy\n", "demand", "weight 'heavy' is not a number")
        self.assert_points_error("id,name,lat,lon,weight\nD1,A,0,0,-5\n", "demand", "0 or more")
        self.assert_points_error("id,name,lat,lon,weight\nD1,A,0,0,nan\n", "demand", "finite number of 0 or more")
        self.assert_points_error("id,name,lat,lon\n", "facilities", "no data rows")
        self.assert_points_error("id,name,lat,lon,weight\nD1,A,0,0,2.5\n", "facilities", "unknown column")
        self.assert_points_error("id,name,lat,lon,category\nF1,One,0,0,school\n", "demand", "unknown column")

    def test_analyze_errors(self):
        dem = [{"id": "D", "name": "d", "lat": 0.0, "lon": 0.0, "weight": 1.0}]
        fac = [{"id": "F", "name": "f", "lat": 0.0, "lon": 0.0, "category": "c"}]
        with self.assertRaises(sc.DataError) as ctx:
            sc.analyze([], dem, [500.0])
        self.assertIn("at least one facility", str(ctx.exception))
        with self.assertRaises(sc.DataError) as ctx:
            sc.analyze(fac, [], [500.0])
        self.assertIn("at least one demand point", str(ctx.exception))
        with self.assertRaises(sc.DataError) as ctx:
            sc.analyze(fac, dem, [500.0], candidates=fac, radius=0)
        self.assertIn("candidate radius", str(ctx.exception))


class SvgAndGeojsonTests(unittest.TestCase):
    def test_svg_structure(self):
        svg = sc.render_svg(build())
        self.assertTrue(svg.startswith("<svg "))
        self.assertTrue(svg.endswith("</svg>\n"))
        self.assertEqual(svg.count("<circle"), 12)  # 10 demand points + 2 legend circles
        self.assertEqual(svg.count("<rect"), 6)  # background, legend key, frame, 3 facilities
        self.assertEqual(svg.count("<polygon"), 6)  # 4 candidates, legend diamond, north arrow
        self.assertIn("1,000 m</text>", svg)  # scale bar
        self.assertIn(">N</text>", svg)
        self.assertIn("Facility coverage map", svg)
        self.assertNotIn("nan", svg.lower())

    def test_svg_escapes_names(self):
        fac = [{"id": "F1", "name": "A & B <clinic>", "lat": 0.0, "lon": 0.0, "category": "c"}]
        dem = [{"id": "D1", "name": "x", "lat": 0.0, "lon": 0.01, "weight": 1.0}]
        svg = sc.render_svg(sc.analyze(fac, dem, [500.0], candidates=None))
        self.assertIn("A &amp; B &lt;clinic&gt;", svg)
        self.assertNotIn("<clinic>", svg)

    def test_svg_degenerate_single_location(self):
        fac = [{"id": "F1", "name": "One", "lat": 31.23, "lon": 121.47, "category": "c"}]
        dem = [{"id": "D1", "name": "Same", "lat": 31.23, "lon": 121.47, "weight": 5.0}]
        svg = sc.render_svg(sc.analyze(fac, dem, [500.0], candidates=None))
        self.assertNotIn("nan", svg.lower())
        self.assertTrue(svg.endswith("</svg>\n"))

    def test_geojson_features(self):
        gj = sc.build_geojson(build())
        self.assertEqual(gj["type"], "FeatureCollection")
        features = gj["features"]
        self.assertEqual(len(features), 17)
        first = features[0]
        self.assertEqual(first["properties"]["kind"], "facility")
        self.assertEqual(first["geometry"]["coordinates"], [121.47, 31.23])  # lon, lat order
        by_id = {f["properties"]["id"]: f for f in features}
        self.assertTrue(by_id["D4"]["properties"]["covered_at_max_threshold"])
        self.assertFalse(by_id["D6"]["properties"]["covered_at_max_threshold"])
        self.assertEqual(by_id["D6"]["properties"]["nearest_id"], "F1")
        self.assertAlmostEqual(by_id["D6"]["properties"]["nearest_m"], 1811.1, delta=0.1)
        self.assertEqual(by_id["C1"]["properties"]["rank"], 1)
        self.assertEqual(by_id["C1"]["properties"]["kind"], "candidate")
        self.assertEqual(len(sc.build_geojson(build(candidates=None))["features"]), 13)


class CliTests(unittest.TestCase):
    def test_cli_out_json_category_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="site-coverage-cli-"))
        out_dir = tmp / "reports"
        base_args = ["--facilities", str(ASSETS / "example-facilities.csv"), "--demand", str(ASSETS / "example-demand.csv")]

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(base_args + ["--candidates", str(ASSETS / "example-candidates.csv"), "--radius", "1000",
                                        "--out", str(out_dir)])
        self.assertEqual(code, 0)
        self.assertIn("# Facility coverage report", buffer.getvalue())
        self.assertIn("Wrote ", buffer.getvalue())
        self.assertIn("## Candidate sites (radius 1,000 m)", (out_dir / "report.md").read_text(encoding="utf-8"))
        self.assertTrue((out_dir / "map.svg").read_text(encoding="utf-8").startswith("<svg "))
        geo = json.loads((out_dir / "coverage.geojson").read_text(encoding="utf-8"))
        self.assertEqual(len(geo["features"]), 17)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(base_args + ["--candidates", str(ASSETS / "example-candidates.csv"), "--radius", "1000", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual(data["demand_points"], 10)
        self.assertEqual(data["candidates"]["ranking"][0]["id"], "C1")

        mixed = tmp / "facilities.csv"
        mixed.write_text((ASSETS / "example-facilities.csv").read_text(encoding="utf-8") +
                         "L1,Central Library,31.2302,121.4702,library\n", encoding="utf-8")
        args = ["--facilities", str(mixed), "--demand", str(ASSETS / "example-demand.csv")]
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(args + ["--category", "library", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual([f["id"] for f in data["facilities"]], ["L1"])
        self.assertIn("(library)", sc.format_markdown(data))

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(args + ["--category", "hospital"])
        self.assertEqual(code, 2)
        self.assertIn("no facilities in category 'hospital'", buffer.getvalue())
        self.assertIn("clinic, library", buffer.getvalue())

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(base_args + ["--radius", "1000"])
        self.assertEqual(code, 2)
        self.assertIn("--radius needs --candidates", buffer.getvalue())

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(["--facilities", str(tmp / "missing.csv"), "--demand", str(ASSETS / "example-demand.csv")])
        self.assertEqual(code, 2)

        bad = tmp / "bad-demand.csv"
        bad.write_text("id,name,lat,lon,weight\nD1,A,0,0,heavy\n", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = sc.main(["--facilities", str(ASSETS / "example-facilities.csv"), "--demand", str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("not a number", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
