# -*- coding: utf-8 -*-
"""Tests for make_figure.py. Run: python -m unittest scripts.test_figures -v"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_figure as mf

NS = "{http://www.w3.org/2000/svg}"


def parse(svg_text: str):
    root = ET.fromstring(svg_text)
    return root


def texts(root):
    return [el.text for el in root.iter(NS + "text")]


def lines_of(root):
    return list(root.iter(NS + "line"))


class TickTests(unittest.TestCase):
    def test_nice_ticks_round_numbers(self):
        self.assertEqual(mf.nice_ticks(0, 10), [0, 2, 4, 6, 8, 10])
        self.assertEqual(mf.nice_ticks(0, 1), [0, 0.2, 0.4, 0.6, 0.8, 1])
        self.assertEqual(mf.nice_ticks(-5, 5), [-4, -2, 0, 2, 4])

    def test_nice_ticks_fractional(self):
        ticks = mf.nice_ticks(0.12, 0.98)
        self.assertTrue(all(0.12 <= t <= 0.98 for t in ticks))
        self.assertGreaterEqual(len(ticks), 3)

    def test_nice_ticks_degenerate_range(self):
        ticks = mf.nice_ticks(3, 3)
        self.assertEqual(ticks[0], 3)
        self.assertGreaterEqual(len(ticks), 2)


class BarTests(unittest.TestCase):
    def spec(self, **extra):
        base = {
            "type": "bar",
            "title": "Accuracy on benchmark X",
            "data": [
                {"label": "Baseline", "value": 71.2, "error": 1.4},
                {"label": "Ours", "value": 78.9, "error": 0.9, "highlight": True},
            ],
            "y_label": "Accuracy (%)",
            "x_label": "Method",
            "y_range": [60, 85],
        }
        base.update(extra)
        return base

    def test_structure_and_values(self):
        root = parse(mf.render_spec(self.spec())[1])
        self.assertEqual(root.tag, NS + "svg")
        texts_seen = texts(root)
        self.assertIn("Accuracy on benchmark X", texts_seen)
        self.assertIn("Accuracy (%)", texts_seen)
        self.assertIn("Method", texts_seen)
        self.assertIn("71.2", texts_seen)
        self.assertIn("78.9", texts_seen)
        self.assertIn("Baseline", texts_seen)
        rects = list(root.iter(NS + "rect"))
        self.assertEqual(len(rects), 1 + 2)  # background + two bars
        self.assertEqual(rects[2].get("fill"), "#D55E00")  # highlighted bar

    def test_error_bars_add_lines(self):
        with_error = parse(mf.render_spec(self.spec())[1])
        without = self.spec()
        for item in without["data"]:
            item.pop("error")
        plain = parse(mf.render_spec(without)[1])
        self.assertEqual(len(lines_of(with_error)), len(lines_of(plain)) + 6)  # 3 lines per error bar

    def test_range_is_respected(self):
        root = parse(mf.render_spec(self.spec())[1])
        labels = texts(root)
        self.assertIn("60", labels)
        self.assertIn("85", labels)

    def test_negative_values(self):
        spec = {
            "type": "bar",
            "data": [{"label": "A", "value": -4}, {"label": "B", "value": 6}],
            "y_range": [-8, 8],
        }
        root = parse(mf.render_spec(spec)[1])
        rects = list(root.iter(NS + "rect"))
        self.assertEqual(len(rects), 3)
        self.assertIn("-4", texts(root))

    def test_many_labels_rotate(self):
        spec = {
            "type": "bar",
            "data": [{"label": f"condition-{i}", "value": i + 1} for i in range(9)],
        }
        svg = mf.render_spec(spec)[1]
        parse(svg)
        self.assertIn("rotate(-30", svg)


class GroupedBarTests(unittest.TestCase):
    def test_bars_legend_and_errors(self):
        spec = {
            "type": "grouped_bar",
            "title": "Ablation",
            "categories": ["Set A", "Set B", "Set C"],
            "series": [
                {"name": "Full", "values": [80, 75, 70], "error": [1, 2, 1]},
                {"name": "No X", "values": [72, 70, 66]},
            ],
            "y_range": [60, 90],
            "y_label": "Score",
        }
        root = parse(mf.render_spec(spec)[1])
        rects = list(root.iter(NS + "rect"))
        self.assertEqual(len(rects), 1 + 6 + 2)  # bg + bars + 2 legend swatches
        seen = texts(root)
        for expected in ("Ablation", "Full", "No X", "Set A", "Set B", "Set C"):
            self.assertIn(expected, seen)

    def test_error_length_mismatch(self):
        spec = {
            "type": "grouped_bar",
            "categories": ["a", "b"],
            "series": [{"name": "s", "values": [1, 2], "error": [0.1]}],
        }
        with self.assertRaises(mf.FigureError):
            mf.render_spec(spec)


class LineAndScatterTests(unittest.TestCase):
    def test_line_structure(self):
        spec = {
            "type": "line",
            "title": "Convergence",
            "x": [0, 1, 2, 3],
            "series": [
                {"name": "Train", "y": [1.0, 0.8, 0.6, 0.5]},
                {"name": "Val", "y": [1.1, 0.9, 0.75, 0.7], "error": [0.05, 0.05, 0.05, 0.05]},
            ],
            "x_label": "Epoch",
            "y_label": "Loss",
        }
        root = parse(mf.render_spec(spec)[1])
        polylines = list(root.iter(NS + "polyline"))
        self.assertEqual(len(polylines), 2)
        self.assertEqual(len(polylines[0].get("points").split()), 4)
        circles = list(root.iter(NS + "circle"))
        self.assertEqual(len(circles), 8)
        seen = texts(root)
        for expected in ("Convergence", "Train", "Val", "Epoch", "Loss"):
            self.assertIn(expected, seen)

    def test_line_series_length_mismatch(self):
        spec = {"type": "line", "x": [0, 1], "series": [{"name": "s", "y": [1]}]}
        with self.assertRaises(mf.FigureError):
            mf.render_spec(spec)

    def test_least_squares(self):
        fit = mf._least_squares([(0, 1), (1, 3), (2, 5)])
        self.assertAlmostEqual(fit[0], 2.0)
        self.assertAlmostEqual(fit[1], 1.0)

    def test_scatter_groups_and_fit(self):
        spec = {
            "type": "scatter",
            "title": "Correlation",
            "points": [
                {"x": 0, "y": 1, "group": "A"}, {"x": 1, "y": 3, "group": "A"},
                {"x": 2, "y": 5, "group": "B"}, {"x": 3, "y": 6.5, "group": "B"},
            ],
            "fit": True,
            "x_label": "x", "y_label": "y",
        }
        svg = mf.render_spec(spec)[1]
        root = parse(svg)
        self.assertEqual(len(list(root.iter(NS + "circle"))), 4)
        dashes = [el for el in root.iter(NS + "line") if el.get("stroke-dasharray")]
        self.assertEqual(len(dashes), 1)
        seen = texts(root)
        for expected in ("Correlation", "A", "B", "x", "y"):
            self.assertIn(expected, seen)

    def test_scatter_single_point(self):
        root = parse(mf.render_spec({"type": "scatter", "points": [{"x": 2, "y": 3}]})[1])
        self.assertEqual(len(list(root.iter(NS + "circle"))), 1)


class FlowTests(unittest.TestCase):
    def test_horizontal_flow(self):
        spec = {
            "type": "flow",
            "title": "Pipeline",
            "steps": [
                {"title": "Collect", "detail": "pull raw logs"},
                {"title": "Clean", "detail": "drop duplicates and normalize timestamps"},
                {"title": "Train", "detail": "fit baseline model"},
            ],
        }
        root = parse(mf.render_spec(spec)[1])
        rects = list(root.iter(NS + "rect"))
        self.assertEqual(len(rects), 1 + 3)
        self.assertEqual(len(list(root.iter(NS + "polygon"))), 2)
        seen = texts(root)
        self.assertIn("Pipeline", seen)
        self.assertIn("Collect", seen)
        self.assertIn("Clean", seen)

    def test_vertical_flow(self):
        spec = {
            "type": "flow",
            "steps": [{"title": f"Step {i}", "detail": "short detail"} for i in range(5)],
            "direction": "vertical",
        }
        root = parse(mf.render_spec(spec)[1])
        self.assertEqual(len(list(root.iter(NS + "rect"))), 1 + 5)
        self.assertEqual(len(list(root.iter(NS + "polygon"))), 4)


class ErrorTests(unittest.TestCase):
    def assert_error(self, spec, fragment):
        with self.assertRaises(mf.FigureError) as ctx:
            mf.render_spec(spec)
        self.assertIn(fragment, str(ctx.exception))

    def test_bad_type_and_empty(self):
        self.assert_error({"type": "pie"}, "type must be one of")
        self.assert_error({"type": "bar", "data": []}, "non-empty")
        self.assert_error({"type": "bar", "data": [{"label": "A"}]}, "must be a number")

    def test_bad_values(self):
        self.assert_error({"type": "bar", "data": [{"label": "A", "value": 1, "color": "blue"}]}, "hex string")
        self.assert_error({"type": "bar", "data": [{"label": "A", "value": 1}], "y_range": [5, 1]}, "greater than low")
        self.assert_error({"type": "bar", "data": [{"label": "A", "value": 1}], "name": "../x"}, "plain file name")
        self.assert_error({"type": "flow", "steps": []}, "non-empty")
        self.assert_error({"type": "flow", "steps": [{"title": "a"}], "direction": "diagonal"}, "direction")


class CliTests(unittest.TestCase):
    def test_cli_single_file_and_spec_list(self):
        tmp = Path(tempfile.mkdtemp(prefix="figures-cli-"))
        spec = {"type": "bar", "name": "acc", "data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}
        spec_path = tmp / "bar.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        out = tmp / "figs" / "acc.svg"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = mf.main([str(spec_path), "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("wrote", buffer.getvalue())
        self.assertTrue(out.is_file())
        self.assertTrue(out.read_text(encoding="utf-8").startswith("<?xml"))

        flow = {"type": "flow", "name": "method", "steps": [{"title": "A"}, {"title": "B"}]}
        list_path = tmp / "list.json"
        list_path.write_text(json.dumps([spec, flow]), encoding="utf-8")
        out_dir = tmp / "bundle"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = mf.main([str(list_path), "--out", str(out_dir)])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in out_dir.glob("*.svg")), ["acc.svg", "method.svg"])

    def test_cli_errors_return_2(self):
        tmp = Path(tempfile.mkdtemp(prefix="figures-cli-"))
        bad = tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = mf.main([str(bad), "--out", str(tmp / "x.svg")])
        self.assertEqual(code, 2)
        dup = tmp / "dup.json"
        dup.write_text(json.dumps([{"type": "bar", "data": [{"label": "a", "value": 1}]},
                                   {"type": "bar", "data": [{"label": "b", "value": 2}]}]), encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = mf.main([str(dup), "--out", str(tmp / "outdir")])
        self.assertEqual(code, 2)
        self.assertIn("duplicate figure name", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
