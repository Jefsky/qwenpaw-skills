# -*- coding: utf-8 -*-
"""Tests for params2mesh.py. Run: python -m unittest scripts/test_params2mesh.py -v"""

from __future__ import annotations

import contextlib
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import params2mesh as p2m


def spec_with(parts, parameters=None, name="test"):
    return {"name": name, "parameters": parameters or {}, "parts": parts}


def build(spec, overrides=None):
    env = p2m.resolve_parameters(spec, overrides or {})
    return p2m.build_mesh(spec, env)


def volume_of(part, overrides=None):
    verts, faces, _ = build(spec_with([part]), overrides)
    return p2m.signed_volume(verts, faces)


class PrimitiveVolumeTests(unittest.TestCase):
    def test_box_volume_and_outward_normals(self):
        self.assertAlmostEqual(volume_of({"primitive": "box", "size": [2, 3, 4]}), 24.0, places=6)

    def test_sphere_volume(self):
        volume = volume_of({"primitive": "sphere", "radius": 2, "segments": 64, "rings": 32})
        self.assertAlmostEqual(volume, 4 / 3 * math.pi * 8, delta=0.01 * 4 / 3 * math.pi * 8)

    def test_cylinder_volume(self):
        volume = volume_of({"primitive": "cylinder", "radius": 1.5, "height": 4, "segments": 128})
        self.assertAlmostEqual(volume, math.pi * 1.5 ** 2 * 4, delta=0.003 * math.pi * 1.5 ** 2 * 4)

    def test_cone_volume(self):
        volume = volume_of({"primitive": "cone", "radius": 1, "height": 3, "segments": 128})
        self.assertAlmostEqual(volume, math.pi, delta=0.003 * math.pi)

    def test_torus_volume(self):
        volume = volume_of({"primitive": "torus", "major_radius": 2, "minor_radius": 0.5, "major_segments": 128, "minor_segments": 64})
        expected = 2 * math.pi ** 2 * 2 * 0.5 ** 2
        self.assertAlmostEqual(volume, expected, delta=0.005 * expected)

    def test_box_rotation_preserves_volume_and_changes_box(self):
        part = {"primitive": "box", "size": [2, 4, 6]}
        verts, faces, _ = build(spec_with([part]))
        lo, hi = p2m.bounding_box(verts)
        rotated = dict(part, rotate=[0, 0, 45])
        rverts, rfaces, _ = build(spec_with([rotated]))
        rlo, rhi = p2m.bounding_box(rverts)
        self.assertAlmostEqual(p2m.signed_volume(verts, faces), 48.0, places=6)
        self.assertAlmostEqual(p2m.signed_volume(rverts, rfaces), 48.0, places=6)
        self.assertAlmostEqual(hi[0] - lo[0], 2.0, places=6)
        self.assertGreater(rhi[0] - rlo[0], 4.0)


class ParametricTests(unittest.TestCase):
    def test_expressions_and_overrides(self):
        spec = spec_with(
            [{"name": "block", "primitive": "box", "size": ["a", "b", "a+b"], "translate": ["a/2", 0, 0]}],
            {"a": 2, "b": 3},
        )
        verts, faces, _ = build(spec)
        self.assertAlmostEqual(p2m.signed_volume(verts, faces), 30.0, places=6)
        verts, faces, _ = build(spec, {"a": 4})
        self.assertAlmostEqual(p2m.signed_volume(verts, faces), 84.0, places=6)

    def test_override_may_use_other_parameters(self):
        spec = spec_with([{"primitive": "box", "size": ["a", 1, 1]}], {"a": 2, "b": 5})
        _, _, _ = build(spec, {"a": "b*2"})  # sanity: no exception
        verts, faces, _ = build(spec, {"a": "b*2"})
        self.assertAlmostEqual(p2m.signed_volume(verts, faces), 10.0, places=6)

    def test_multi_part_mesh_sums_volumes(self):
        spec = spec_with([
            {"name": "base", "primitive": "box", "size": [4, 2, 1], "translate": [0, 0, 0.5]},
            {"name": "post", "primitive": "cylinder", "radius": 0.5, "height": 3, "segments": 96, "translate": [0, 0, 2.5]},
        ])
        verts, faces, summary = build(spec)
        self.assertEqual([item["name"] for item in summary], ["base", "post"])
        self.assertEqual(len(verts), 8 + 2 * 96 + 2)
        expected = 8.0 + math.pi * 0.25 * 3
        self.assertAlmostEqual(p2m.signed_volume(verts, faces), expected, delta=0.01 * expected)


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="params2mesh-"))
        self.spec = spec_with([{"name": "cube", "primitive": "box", "size": [1, 1, 1]}], name="unit cube")
        self.verts, self.faces, _ = build(self.spec)

    def test_ascii_stl(self):
        path = self.tmp / "cube.stl"
        p2m.write_ascii_stl(path, "unit cube", self.verts, self.faces)
        text = path.read_text(encoding="ascii")
        self.assertTrue(text.startswith("solid unit_cube"))
        self.assertTrue(text.rstrip().endswith("endsolid unit_cube"))
        self.assertEqual(text.count("facet normal"), 12)
        self.assertEqual(text.count("vertex"), 36)

    def test_binary_stl_size(self):
        path = self.tmp / "cube_bin.stl"
        p2m.write_binary_stl(path, "unit cube", self.verts, self.faces)
        self.assertEqual(path.stat().st_size, 84 + 50 * len(self.faces))

    def test_obj(self):
        path = self.tmp / "cube.obj"
        p2m.write_obj(path, "unit cube", self.verts, self.faces)
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sum(1 for line in lines if line.startswith("v ")), 8)
        self.assertEqual(sum(1 for line in lines if line.startswith("f ")), 12)
        self.assertIn("o unit_cube", lines)

    def test_cli_writes_file_and_lists(self):
        spec_path = self.tmp / "spec.json"
        spec_path.write_text(json.dumps({
            "name": "cli-demo",
            "parameters": {"w": 2},
            "parts": [{"primitive": "box", "size": ["w", 1, 1]}],
        }), encoding="utf-8")
        out = self.tmp / "out" / "demo.obj"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = p2m.main([str(spec_path), "--out", str(out), "--set", "w=3"])
        self.assertEqual(code, 0)
        self.assertIn("signed volume: 3", buffer.getvalue())
        self.assertTrue(out.is_file())
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = p2m.main([str(spec_path), "--list"])
        self.assertEqual(code, 0)
        self.assertIn("w = 2", buffer.getvalue())


class ErrorTests(unittest.TestCase):
    def assert_spec_error(self, spec, fragment, overrides=None):
        with self.assertRaises(p2m.SpecError) as ctx:
            build(spec, overrides)
        self.assertIn(fragment, str(ctx.exception))

    def test_unknown_parameter(self):
        self.assert_spec_error(spec_with([{"primitive": "box", "size": ["nope", 1, 1]}]), "unknown parameter 'nope'")

    def test_unknown_primitive_and_field(self):
        self.assert_spec_error(spec_with([{"primitive": "pyramid"}]), "primitive must be one of")
        self.assert_spec_error(spec_with([{"primitive": "box", "size": [1, 1, 1], "radius": 2}]), "unknown field")

    def test_missing_required_and_bad_ranges(self):
        self.assert_spec_error(spec_with([{"primitive": "box"}]), "box requires size")
        self.assert_spec_error(spec_with([{"primitive": "sphere", "radius": -1}]), "greater than 0")
        self.assert_spec_error(spec_with([{"primitive": "cylinder", "radius": 1, "height": 1, "segments": 999}]), "between 3 and 256")
        self.assert_spec_error(spec_with([{"primitive": "torus", "major_radius": 1, "minor_radius": 1}]), "smaller than major_radius")

    def test_expression_errors(self):
        self.assert_spec_error(spec_with([{"primitive": "box", "size": ["1/0", 1, 1]}]), "division by zero")
        self.assert_spec_error(spec_with([{"primitive": "box", "size": ["__import__('os')", 1, 1]}]), "only numbers")

    def test_bad_overrides(self):
        spec = spec_with([{"primitive": "box", "size": ["a", 1, 1]}], {"a": 2})
        self.assert_spec_error(spec, "unknown parameter", {"zzz": "1"})
        with self.assertRaises(p2m.SpecError):
            p2m._parse_overrides(["noequals"])
        with self.assertRaises(p2m.SpecError):
            p2m._parse_overrides(["1bad=3"])


if __name__ == "__main__":
    unittest.main()
